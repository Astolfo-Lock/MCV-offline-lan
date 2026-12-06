using System;
using System.IO;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Text.RegularExpressions;
using System.Linq;
using Newtonsoft.Json.Linq;
using Gameloft.Engine;
using Gameloft.OnlinePlatform;
using Gameloft.Templates;

[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

// Retains the shipped entry point. Only the workspace client uses this bridge.
namespace EngineBridge
{
    public sealed class Class1
    {
        private static MainLoop.OnStartedFunction originalStarted;
        private static MainLoop.OnStartedFunction diagnosticStarted;
        private static string logDirectory;
        private static int hostExceptionCount;
        private static Task hostStartup;
        private static Task networkStartup;
        private static Task hostedMatchStartup;
        private static Task postMatchReturn;
        private static LocalClientIdentity localIdentity;

        private sealed class LocalClientIdentity
        {
            public string Credential;
            public string Password;
            public string DeviceId;
            public string BootstrapUrl;
            public bool IsPlayer;
        }

        private static LocalClientIdentity ReadLocalIdentity()
        {
            if (localIdentity != null) return localIdentity;
            string configPath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "local-account.json");
            if (!File.Exists(configPath))
                throw new InvalidOperationException("Provision a player account before starting the network client.");
            JObject config = JObject.Parse(File.ReadAllText(configPath));
            LocalClientIdentity identity = new LocalClientIdentity { Credential = (string)config["credential"], Password = (string)config["password"], DeviceId = (string)config["device_id"], BootstrapUrl = (string)config["bootstrap_url"], IsPlayer = true };
            Uri address;
            if (!Regex.IsMatch(identity.Credential ?? "", "^fed_id:[a-z][a-z0-9_-]{0,31}$") || identity.Credential == "fed_id:local-server" || string.IsNullOrEmpty(identity.Password) || string.IsNullOrEmpty(identity.DeviceId) || identity.Password.IndexOfAny(new[] { '\r', '\n' }) >= 0 || identity.DeviceId.IndexOfAny(new[] { '\r', '\n' }) >= 0 || !Uri.TryCreate(identity.BootstrapUrl, UriKind.Absolute, out address) || !LocalNetworking.IsSupportedOrigin(address) || address.Port != 18080)
                throw new InvalidOperationException("Invalid local player configuration.");
            return localIdentity = identity;
        }

        public void Start()
        {
            logDirectory = Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "..", "research", "runtime"));
            Directory.CreateDirectory(logDirectory);
            bool isHost = Array.IndexOf(Environment.GetCommandLineArgs(), "-Server") >= 0;
            bool isNetworkProbe = Array.IndexOf(Environment.GetCommandLineArgs(), "-LocalRoomProbe") >= 0;
            bool secondClient = Path.GetFileName(AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar)) == "network-client-two";
            StreamWriter writer = new StreamWriter(Path.Combine(logDirectory, isHost ? "host-managed-console.log" : isNetworkProbe ? secondClient ? "network-two-managed-console.log" : "network-managed-console.log" : "managed-console.log"), true, new UTF8Encoding(false));
            writer.AutoFlush = true;
            string secretPath = Path.Combine(logDirectory, "host-secret.txt");
            Console.SetOut(TextWriter.Synchronized(new RedactedWriter(writer, File.Exists(secretPath) ? File.ReadAllText(secretPath).Trim() : null)));
            Console.SetError(Console.Out);
            Record("Bridge entered; CLI=" + string.Join(" | ", Environment.GetCommandLineArgs()));
            AppDomain.CurrentDomain.ProcessExit += (sender, e) => Record("PROCESS EXIT");
            AppDomain.CurrentDomain.UnhandledException += delegate(object sender, UnhandledExceptionEventArgs e)
            {
                Record("UNHANDLED " + e.ExceptionObject);
            };
            if (isHost)
            {
                NativeCrashObserver.Install(Path.Combine(logDirectory, "dumps"));
                AppDomain.CurrentDomain.FirstChanceException += (sender, e) =>
                {
                    string stack = e.Exception.StackTrace ?? "";
                    if ((stack.Contains("ServerManager") || stack.Contains("Gameloft.Engine.World")) && Interlocked.Increment(ref hostExceptionCount) <= 20)
                        Record("HOST FIRST CHANCE " + e.Exception);
                };
            }
            FieldInfo callback = typeof(MainLoop).GetField("OnStartedDelegate", BindingFlags.Static | BindingFlags.NonPublic);
            if (callback == null) throw new MissingFieldException("MainLoop.OnStartedDelegate");
            originalStarted = (MainLoop.OnStartedFunction)callback.GetValue(null);
            diagnosticStarted = OnStarted;
            callback.SetValue(null, diagnosticStarted);
            try
            {
                string[] args = Environment.GetCommandLineArgs();
                int result = MainLoop.Start(MainLoop.ModeType.NativeHostsDotNet, args);
                Record("MainLoop.Start returned " + result);
            }
            catch (Exception exception)
            {
                Record("START ERROR " + exception);
                throw;
            }
        }

        private static int OnStarted(string arguments)
        {
            Record("Native arguments=" + arguments);
            try
            {
                bool networkProbe = Array.IndexOf(Environment.GetCommandLineArgs(), "-LocalRoomProbe") >= 0;
                // Supply this prototype's credential in memory, never in the process command line.
                if (networkProbe)
                {
                    LocalClientIdentity identity = ReadLocalIdentity();
                    arguments += "\n-Credential\n" + identity.Credential + "\n-Password\n" + identity.Password + "\n-DeviceId\n" + identity.DeviceId + "\n-EnvironmentSwitcherUrl\n" + identity.BootstrapUrl;
                }
                int result = originalStarted(arguments);
                Record("GameApplication created; root=" + GameApplication.Instance.RootPath + "; level=" + GameApplication.Instance.Args.Level + "; serverLocation=" + GameApplication.Instance.Args.ServerLocation);
                if (GameApplication.Instance.Args.Server)
                {
                    GameApplication.Instance.WorldAdded += (sender, e) =>
                    {
                        World world = e.Item;
                        Record("HOST WORLD added; headless=" + world.Headless + "; server=" + world.IsServer);
                        world.PlayModeChanged += (source, mode) => Record("HOST WORLD playMode=" + world.PlayMode + "; level=" + world.CurrentLevelPath);
                        world.ExceptionOccured += (source, failure) => Record("HOST WORLD ERROR " + failure.Exception);
                        ObserveWorld(world, "HOST");
                    };
                    // Native world construction must resume on the engine's synchronization context.
                    hostStartup = StartHost();
                }
                else if (networkProbe)
                {
                    GameApplication.Instance.World.Client.AutoConnect = false;
                    networkStartup = StartNetworkClient();
                }
                return result;
            }
            catch (Exception exception)
            {
                Record("CREATE ERROR " + exception);
                throw;
            }
        }

        private static async Task StartNetworkClient()
        {
            try
            {
                World world = GameApplication.Instance.World;
                world.PlayModeChanged += (sender, mode) => Record("NETWORK WORLD playMode=" + world.PlayMode + "; level=" + world.CurrentLevelPath);
                world.ExceptionOccured += (sender, failure) => Record("NETWORK WORLD ERROR " + failure.Exception);
                ObserveWorld(world, "NETWORK");
                int synchronizationMessages = 0;
                world.Synchronization.Synchronized += () => { if (++synchronizationMessages == 1) Record("NETWORK synchronization data applied"); };
                world.Synchronization.SynchronizationException += failure => Record("NETWORK SYNCHRONIZATION ERROR " + failure);
                ClientLink completedLink = null;
                System.Collections.Generic.HashSet<Game.GameplayComponent> observedGameplay = new System.Collections.Generic.HashSet<Game.GameplayComponent>();
                Action observeCompletion = () =>
                {
                    Game.GameplayComponent gameplay = world.GetGlobalComponent<Game.GameplayComponent>();
                    if (gameplay == null || !observedGameplay.Add(gameplay)) return;
                    gameplay.GameMatchOverHandler += (sender, result) =>
                    {
                        if (result != null && gameplay.CurrentMatch != null && gameplay.CurrentMatch.IsMatchOver)
                        {
                            completedLink = world.Client.CurrentClientLink;
                            Record("NETWORK POSTMATCH original match completion observed; link=" + (completedLink == null ? "none" : completedLink.Id) + "; mode=" + gameplay.GameMode);
                        }
                    };
                };
                world.PlayModeChanged += (sender, mode) => { if (world.PlayMode == PlayMode.Playing) observeCompletion(); };
                observeCompletion();
                ClientLink previousLink = world.Client.CurrentClientLink;
                world.Client.PropertyChanged += (sender, name) =>
                {
                    if (name != "CurrentClientLink") return;
                    ClientLink currentLink = world.Client.CurrentClientLink;
                    bool gameplayLink = previousLink != null && (previousLink.Id == "quickMatch" || previousLink.Id == "TrainingMatchWithBots");
                    Game.GameplayComponent completedGameplay = world.GetGlobalComponent<Game.GameplayComponent>();
                    bool wasCompleted = gameplayLink && (completedLink == previousLink || (completedGameplay != null && completedGameplay.CurrentMatch != null && completedGameplay.CurrentMatch.IsMatchOver));
                    bool closedGameplay = gameplayLink && currentLink != null && currentLink.Id == "ts";
                    previousLink = currentLink;
                    if (closedGameplay) completedLink = null;
                    if (closedGameplay && (postMatchReturn == null || postMatchReturn.IsCompleted))
                        postMatchReturn = ReturnFromCompletedMatch(world, currentLink, wasCompleted);
                };
                world.Client.AutoConnect = false;
                LocalClientIdentity identity = ReadLocalIdentity();
                world.Authentication.InitialScopesClient = new System.Collections.Generic.List<string> { "auth", "lobby", "config", "storage_ro" };
                if (!identity.IsPlayer) world.Authentication.InitialScopesClient.Add("lobby_admin");
                Federation federation = await world.OnlinePlatform.FederationFor(GameApplication.Instance.ClientId, CancellationToken.None);
                Session session = await federation.OpenSession(new Credential(identity.Credential), identity.Password, identity.DeviceId, null, world.Authentication.InitialScopesClient, CancellationToken.None);
                if (!session.IsOpen) throw new InvalidOperationException("Local authentication failed.");
                typeof(AuthenticationComponent).GetProperty("Session").GetSetMethod(true).Invoke(world.Authentication, new object[] { session });
                Record("NETWORK authenticated; credential=" + world.Authentication.FedId);
                while (world.PlayMode != PlayMode.Playing || world.CurrentLevelPath != GameApplication.Instance.Args.Level) await Task.Delay(100);
                await Task.Delay(500);
                Uri origin = new Uri(identity.BootstrapUrl);
                GameApplication.Instance.Args.ServerLocation = ClientComponent.ServerLocation.Remote;
                GameApplication.Instance.Args.Offline = false;
                if (Array.IndexOf(Environment.GetCommandLineArgs(), "-StandaloneJoin") >= 0)
                {
                    Game.UIComponent setupUI = Game.UISceneExtentions.GetUI(world);
                    if (setupUI != null) setupUI.AgeGateRequired += (sender, request) =>
                    {
                        Record("STANDALONE FIRST-RUN waitingForInput=True");
                        request.Item1.Task.ContinueWith(task =>
                        {
                            if (task.Status == TaskStatus.RanToCompletion) Record("STANDALONE FIRST-RUN waitingForInput=False");
                        }, TaskScheduler.Default);
                    };
                }
                bool initiation = IsInitiationMode();
                bool menuProbe = initiation || Array.IndexOf(Environment.GetCommandLineArgs(), "-LocalMenuProbe") >= 0;
                if (menuProbe || Array.IndexOf(Environment.GetCommandLineArgs(), "-LocalTransactionMenus") >= 0)
                    await ConnectTransactionServer(world, session, origin);
                world.PlayModeChanged += (sender, mode) => InstallLocalMatchAction(world, session, origin);
                world.Synchronization.Synchronized += () => InstallLocalMatchAction(world, session, origin);
                InstallLocalMatchAction(world, session, origin);
                if (initiation)
                {
                    Game.ProfileManagerComponent manager = world.GetGlobalComponent<Game.ProfileManagerComponent>();
                    Game.PlayerProfileComponent profile = manager.GetPlayerProfile(session.FedId);
                    Record("NETWORK INITIATION menus ready; offlineVictories=" + profile.AllTimeOfflineVictories + "; pvpActivated=" + profile.PVPActivated + "; lanMatches=" + profile.AllTimePVPMatches);
                }
                if (menuProbe) return;
                await RequestHostedMatch(world, session, origin);
            }
            catch (Exception exception) { Record("NETWORK ERROR " + exception); }
        }

        private static async Task ReturnFromCompletedMatch(World world, ClientLink ts, bool wasCompleted)
        {
            try
            {
                // Capture completion before unloading gameplay; let Close finish.
                await Task.Delay(250, world.CancellationToken);
                Game.GameplayComponent gameplay = world.GetGlobalComponent<Game.GameplayComponent>();
                bool completed = wasCompleted || (gameplay != null && gameplay.CurrentMatch != null && gameplay.CurrentMatch.IsMatchOver);
                if (!completed || world.Client.CurrentClientLink != ts
                    || (ts.IsConnected && ts.Connection != null && !ts.Connection.Paused && world.Synchronization.IsConnected)) return;
                Record("NETWORK POSTMATCH original return requested; TS connected=" + ts.IsConnected + "; paused=" + (ts.Connection != null && ts.Connection.Paused) + "; capturedCompletion=" + wasCompleted);
                using (CancellationTokenSource timeout = CancellationTokenSource.CreateLinkedTokenSource(world.CancellationToken))
                {
                    timeout.CancelAfter(45000);
                    // The original shared ExitGameplay task may already be waiting
                    // for this link. Restore transport before awaiting that task.
                    if (!ts.IsConnected)
                        await AwaitPostMatchStep(RestorePostMatchTransactionLink(world, ts, timeout.Token), timeout.Token);
                    if (world.Client.CurrentClientLink != ts) return;
                    if (gameplay != null && gameplay.CurrentMatch != null)
                    {
                        Record("NETWORK POSTMATCH awaiting original gameplay exit");
                        await AwaitPostMatchStep(gameplay.ExitGameplay(timeout.Token), timeout.Token);
                    }
                    if (world.Client.CurrentClientLink != ts) return;
                    if (!ts.IsConnected)
                        throw new InvalidOperationException("Transaction link disconnected during the original gameplay exit.");
                    // ExitGameplay may already have resumed/synchronized TS.
                    // Do not reload its profile twice and discard new UI claims.
                    if (ts.Connection == null || ts.Connection.Paused || !world.Synchronization.IsConnected)
                    {
                        ResultWithException resumed = await world.Client.ResumeServer(ts, new JObject(), timeout.Token);
                        if (!resumed) throw resumed.Exception ?? new InvalidOperationException("Post-match TS resume failed.");
                        world.Synchronization.StartSynchronization();
                    }
                    while (!world.Synchronization.IsConnected || world.PlayMode != PlayMode.Playing || world.CurrentLevelPath != "Levels/Menus.level")
                        await Task.Delay(100, timeout.Token);
                    Record("NETWORK POSTMATCH original return finished; TS connected=" + ts.IsConnected + "; paused=" + (ts.Connection != null && ts.Connection.Paused) + "; synchronized=" + world.Synchronization.IsConnected + "; level=" + world.CurrentLevelPath);
                }
            }
            catch (Exception failure) { Record("NETWORK POSTMATCH ERROR " + failure); }
        }

        private static async Task AwaitPostMatchStep(Task operation, CancellationToken ct)
        {
            // SharedTask can return a task created with a different token.
            // Bound our wait without replacing or reporting success for it.
            Task cancelled = Task.Delay(Timeout.Infinite, ct);
            Task finished = await Task.WhenAny(operation, cancelled);
            if (finished != operation) ct.ThrowIfCancellationRequested();
            await operation;
        }

        private static async Task RestorePostMatchTransactionLink(World world, ClientLink ts, CancellationToken ct)
        {
            if (world.Client.CurrentClientLink != ts || ts.IsConnected) return;
            LocalClientIdentity identity = ReadLocalIdentity();
            Uri origin = new Uri(identity.BootstrapUrl);
            Session session = world.Authentication.Session;
            if (session == null || !session.IsOpen)
                throw new InvalidOperationException("Post-match recovery requires the existing authenticated session.");
            // A disconnected transaction World can have been removed. Obtain
            // a real descriptor through the same authenticated local service.
            Room room = await session.GetService<MatchmakerService>().QuickLaunch("ts", ct, origin.Host, origin.Port);
            ValidateRoomHost(room, origin);
            if (world.Client.CurrentClientLink != ts) return;
            bool synchronizeOnConnect = ts.Settings.StartSynchronizationUponConnection;
            try
            {
                ts.Settings.RoomId = room.Id;
                ts.Settings.LobbyHost = room.LobbyHost;
                ts.Settings.LobbyPort = room.LobbyPort;
                ts.Settings.RoomUser = new RoomUser(session);
                ts.Settings.AnubisCommand = ClientComponent.AnubisCommand.JoinRoom;
                // Keep the offline result in memory until the original queued
                // SendMatchResult/ExitGameplay/ResumeServer flow has run.
                ts.Settings.StartSynchronizationUponConnection = false;
                ts.SaveSettings();
                ts.Room = room;
                Record("NETWORK POSTMATCH restoring authenticated TS transport");
                ResultWithException connected = await world.Client.Connect(ts, ct);
                if (!connected) throw connected.Exception ?? new InvalidOperationException("Post-match TS reconnection failed.");
                Record("NETWORK POSTMATCH TS transport restored; ready=" + ts.IsReady);
            }
            finally
            {
                ts.Settings.StartSynchronizationUponConnection = synchronizeOnConnect;
                ts.SaveSettings();
            }
        }

        private static bool IsInitiationMode()
        {
            return Array.IndexOf(Environment.GetCommandLineArgs(), "-LocalInitiationMenu") >= 0;
        }

        private static void InstallLocalMatchAction(World world, Session session, Uri origin)
        {
            // In this explicit mode the game's own UI delegate and RPC decide
            // onboarding, rewards and progression. Never redirect it to LAN.
            if (IsInitiationMode()) return;
            Game.UIComponent ui = Game.UISceneExtentions.GetUI(world);
            if (ui != null)
            {
                ui.OverrideNativeFunction("StartAutoMatch", new Action(() => RunHostedMatchFromMenu(world, session, origin)));
                ui.OverrideNativeFunction("StartGroupPlay", new Action(() => RunHostedMatchFromMenu(world, session, origin)));
            }
        }

        // Called from patched original entry points as well as the UI override.
        // Steam's original assembly and non-network/tutorial execution are untouched.
        public static bool TryStartHostedMatch(Game.GameClientComponent client)
        {
            if (Array.IndexOf(Environment.GetCommandLineArgs(), "-LocalRoomProbe") < 0) return false;
            if (IsInitiationMode())
            {
                Game.ProfileManagerComponent manager = client.World.GetGlobalComponent<Game.ProfileManagerComponent>();
                Session initiationSession = client.World.Authentication.Session;
                Game.PlayerProfileComponent profile = manager == null || initiationSession == null ? null : manager.GetPlayerProfile(initiationSession.FedId);
                if (profile != null && profile.IsInitialized && profile.PVPActivated)
                {
                    Record("NETWORK INITIATION completed; use the separate LAN launcher");
                    Game.UIComponent ui = Game.UISceneExtentions.GetUI(client.World);
                    if (ui != null)
                    {
                        ui.DispatchEvent("MatchmakingCompleted", new { LoadingType = ui.CurrentLoadingType, IsGameplay = true });
                        ui.ShowInfoPopup("La iniciación ya está completada. Cierra esta ventana y abre JUGAR_LAN.cmd para jugar en el servidor.");
                    }
                    return true;
                }
                Record("NETWORK INITIATION original matchmaking entry; level=" + client.World.CurrentLevelPath);
                return false; // Execute the preserved original method body.
            }
            World world = client.World;
            Session session = world.Authentication.Session;
            if (session == null || !session.IsOpen) return false;
            LocalClientIdentity identity = ReadLocalIdentity();
            if (!identity.IsPlayer) return false;
            Record("NETWORK LOCAL MATCH native button requested; level=" + world.CurrentLevelPath);
            RunHostedMatchFromMenu(world, session, new Uri(identity.BootstrapUrl));
            return true;
        }

        private static async void RunHostedMatchFromMenu(World world, Session session, Uri origin)
        {
            Record("NETWORK CLASSIC selected; requesting shared match; host=" + origin.Host);
            try { await RequestHostedMatch(world, session, origin, true); }
            catch (Exception failure)
            {
                Record("NETWORK LOCAL MATCH ERROR " + failure);
                Game.UIComponent ui = Game.UISceneExtentions.GetUI(world);
                if (ui != null)
                {
                    // The original ConnectGameplayServer finally uses this event
                    // for failure too: it terminates searching, not a success result.
                    ui.DispatchEvent("MatchmakingCompleted", new { LoadingType = ui.CurrentLoadingType, IsGameplay = true });
                    ui.ShowInfoPopup("No se pudo entrar a la partida compartida. Puede estar completa o iniciándose; vuelve a intentarlo. No se creará una partida separada.");
                }
            }
        }

        private static Task RequestHostedMatch(World world, Session session, Uri origin, bool acquire = false)
        {
            if (hostedMatchStartup != null && !hostedMatchStartup.IsCompleted) return hostedMatchStartup;
            ClientLink current = world.Client.CurrentClientLink;
            if (current != null && current.Id == "quickMatch" && current.IsReady) return Task.FromResult(true);
            return hostedMatchStartup = JoinHostedGameplay(world, session, origin, acquire);
        }

        private static async Task JoinHostedGameplay(World world, Session session, Uri origin, bool acquire)
        {
                Room room = acquire ? await AcquireHostedRoom(session, origin) : await FindHostedRoom(session, origin);
                ClientLink link = world.Client.Links.Find(item => item.Id == "quickMatch");
                if (link == null) throw new InvalidOperationException("Missing quickMatch link.");
                link.Settings.ServerLocation = ClientComponent.ServerLocation.Remote;
                link.Settings.AnubisCommand = ClientComponent.AnubisCommand.JoinRoom;
                link.Settings.ServerType = "gs";
                link.Settings.PauseCurrentLinkUponConnection = true;
                link.Settings.EnableReliableChannel = true;
                link.Settings.EnableUnreliableChannel = true;
                link.Settings.RoomId = room.Id;
                link.Settings.LobbyHost = room.LobbyHost;
                link.Settings.LobbyPort = room.LobbyPort;
                link.Settings.RoomUser = new RoomUser(session);
                link.SaveSettings();
                await link.JoinRoom(CancellationToken.None);
                room = link.Room;
                ValidateRoomHost(room, origin);
                Record("NETWORK lobby membership registered; credential=" + session.FedId + "; room=" + room.Id);
                GameApplication.Instance.Args.ServerLocation = ClientComponent.ServerLocation.Remote;
                GameApplication.Instance.Args.Offline = false;
                Record("NETWORK connecting room=" + room.Id + "; link=" + link.Id);
                Game.GameClientComponent client = (Game.GameClientComponent)world.Client;
                ResultWithException connected = await client.ConnectGameplayServer(link, room, CancellationToken.None, false);
                Record("NETWORK connected=" + (bool)connected + "; ready=" + link.IsReady + "; error=" + connected.Exception);
                if (!connected) throw connected.Exception ?? new InvalidOperationException("Gameplay connection failed.");
                // Exercise the original spawn RPC only after the synchronized player exists.
                for (int i = 0; i < 200; ++i)
                {
                    Game.MultiplayerComponent multiplayer = world.GetGlobalComponent<Game.MultiplayerComponent>();
                    Game.GameplayComponent gameplay = world.GetGlobalComponent<Game.GameplayComponent>();
                    if (world.PlayMode == PlayMode.Playing && world.CurrentLevelPath != "Levels/Menus.level" && multiplayer != null && multiplayer.MyPlayer != null && multiplayer.MyPlayer.Profile != null && multiplayer.MyPlayer.Profile.IsInitialized && gameplay != null && gameplay.CurrentMatch != null)
                    {
                        Record("NETWORK loaded profile; matches=" + multiplayer.MyPlayer.Profile.AllTimePVPMatches + "; kills=" + multiplayer.MyPlayer.Profile.Kills + "; credits=" + multiplayer.MyPlayer.Profile.Credits + "; versusCoins=" + multiplayer.MyPlayer.Profile.VersusCoins);
                        Record("NETWORK character selection requested; existingCharacter=" + (multiplayer.MyCharacter != null) + "; profileMercs=" + multiplayer.MyPlayer.Profile.Mercs.Count + "; level=" + world.CurrentLevelPath);
                        if (multiplayer.MyCharacter == null)
                        {
                            typeof(Game.MultiplayerComponent).GetMethod("DisplayCharacterSelectionScreen", BindingFlags.Instance | BindingFlags.NonPublic).Invoke(multiplayer, null);
                            Record("NETWORK original character selection displayed");
                        }
                        break;
                    }
                    await Task.Delay(100);
                }
        }

        private static async Task ConnectTransactionServer(World world, Session session, Uri origin)
        {
            using (CancellationTokenSource timeout = new CancellationTokenSource())
            {
                timeout.CancelAfter(TimeSpan.FromMinutes(15));
                Room room = await session.GetService<MatchmakerService>().QuickLaunch("ts", timeout.Token, origin.Host, origin.Port);
                ValidateRoomHost(room, origin);
                ClientLink ts = world.Client.Links.Find(item => item.Id == "ts");
                if (ts == null) throw new InvalidOperationException("Missing ts link.");
                ts.Settings.ServerLocation = ClientComponent.ServerLocation.Remote;
                ts.Settings.AnubisCommand = ClientComponent.AnubisCommand.JoinRoom;
                ts.Settings.ServerType = "ts";
                ts.Settings.InitialLevel = "Levels/Menus.level";
                ts.Settings.RoomUser = new RoomUser(session);
                ts.Settings.RoomId = room.Id;
                ts.Settings.LobbyHost = room.LobbyHost;
                ts.Settings.LobbyPort = room.LobbyPort;
                ts.Settings.PauseCurrentLinkUponConnection = true;
                ts.Settings.StartSynchronizationUponConnection = true;
                ts.SaveSettings();
                ts.Room = room;
                bool synchronizedProfile = false;
                world.Synchronization.Synchronized += () => { synchronizedProfile = true; };
                Record("NETWORK TS connecting room=" + room.Id);
                ResultWithException connected = await world.Client.Connect(ts, timeout.Token);
                Record("NETWORK TS connected=" + (bool)connected + "; ready=" + ts.IsReady + "; error=" + connected.Exception);
                if (!connected) throw connected.Exception ?? new InvalidOperationException("TS connection failed.");
                while (!timeout.IsCancellationRequested)
                {
                    Game.ProfileManagerComponent manager = world.GetGlobalComponent<Game.ProfileManagerComponent>();
                    Game.PlayerProfileComponent profile = manager == null ? null : manager.GetPlayerProfile(session.FedId);
                    if (world.CurrentLevelPath == "Levels/Menus.level" && world.PlayMode == PlayMode.Playing && world.Client.CurrentClientLink == ts
                        && synchronizedProfile && world.Synchronization.IsConnected && profile != null && profile.IsInitialized && profile.FedId == session.FedId)
                    {
                        Record("NETWORK TS menus ready; matches=" + profile.AllTimePVPMatches + "; credits=" + profile.Credits + "; versusCoins=" + profile.VersusCoins);
                        if (Array.IndexOf(Environment.GetCommandLineArgs(), "-LocalClaimMasteryProbe") >= 0)
                            await ClaimPendingMastery(world, profile, timeout.Token);
                        if (Array.IndexOf(Environment.GetCommandLineArgs(), "-LocalShopProbe") >= 0)
                            await ProbeLocalShop(world, profile, timeout.Token);
                        if (Array.IndexOf(Environment.GetCommandLineArgs(), "-LocalWeaponProbe") >= 0)
                            await ProbeLocalWeapons(world, profile, timeout.Token);
                        if (Array.IndexOf(Environment.GetCommandLineArgs(), "-LocalWeaponVerify") >= 0)
                            VerifyRestoredWeapons(profile);
                        if (Array.IndexOf(Environment.GetCommandLineArgs(), "-LocalEditorInventoryProbe") >= 0)
                            await VerifyEditorInventory(world, profile, timeout.Token);
                        return;
                    }
                    await Task.Delay(100, timeout.Token);
                }
                timeout.Token.ThrowIfCancellationRequested();
            }
        }

        private static async Task VerifyEditorInventory(World world, Game.PlayerProfileComponent profile, CancellationToken ct)
        {
            if (profile.PlayerName != "SHOP TEST") throw new InvalidOperationException("Editor verification requires an isolated SHOP TEST profile.");
            JObject expected = JObject.Parse(File.ReadAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "..", "research", "runtime", "editor-inventory-expected.json")));
            var totals = new System.Collections.Generic.Dictionary<string, int>();
            foreach (JProperty entry in expected.Properties())
            {
                var agent = profile.GetMerc(entry.Name);
                if (agent == null) throw new InvalidOperationException("Editor inventory agent missing");
                foreach (JProperty category in ((JObject)entry.Value).Properties())
                {
                    var owned = (System.Collections.IEnumerable)typeof(Game.Merc.ShortDef).GetProperty(category.Name).GetValue(agent, null);
                    var ids = new System.Collections.Generic.HashSet<string>(owned.Cast<string>());
                    foreach (JToken id in category.Value)
                    {
                        if (!ids.Contains(id.Value<string>())) throw new InvalidOperationException("Editor unlock missing: " + entry.Name + "/" + category.Name + "/" + id);
                    }
                    if (!totals.ContainsKey(category.Name)) totals[category.Name] = 0;
                    totals[category.Name] += category.Value.Count();
                }
            }
            await profile.ForceSaveProfile(ct);
            Record("NETWORK EDITOR INVENTORY verified agents=" + expected.Properties().Count() + "; " + string.Join("; ", totals.Select(x => x.Key + "=" + x.Value).ToArray()));
        }

        private static void VerifyRestoredWeapons(Game.PlayerProfileComponent profile)
        {
            if (profile.PlayerName != "SHOP TEST") throw new InvalidOperationException("Weapon verification requires an isolated SHOP TEST profile.");
            JObject catalog = JObject.Parse(File.ReadAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "..", "assets", "store", "catalog.json")));
            int restored = 0;
            foreach (JToken weapon in catalog["weapons"])
            {
                string agentId = weapon.Value<string>("merc"), weaponId = weapon.Value<string>("weapon");
                var agent = profile.GetMerc(agentId);
                if (!agent.Weapons.Contains(weaponId) || agent.EquippedWeapon != weaponId || agent.WeaponsFragments[weaponId] != 7)
                    throw new InvalidOperationException("Reloaded weapon state differs: " + weaponId);
                restored++;
            }
            Record("NETWORK WEAPONS RELOADED ownedAndEquipped=" + restored + "; fragmentsPreserved=" + restored + "; balance=" + profile.HardCurrency);
            if (restored != 13 || profile.HardCurrency != 7000) throw new InvalidOperationException("Reloaded weapon count/balance differs");
        }

        private static async Task ProbeLocalWeapons(World world, Game.PlayerProfileComponent profile, CancellationToken ct)
        {
            if (profile.PlayerName != "SHOP TEST") throw new InvalidOperationException("Weapon probe requires an isolated SHOP TEST profile.");
            OfflineStoreBase store = null;
            Game.GameTimeLimitedEventsComponent events = null;
            for (int i = 0; i < 150; i++)
            {
                store = world.Root.AllComponents.OfType<OfflineStoreBase>().FirstOrDefault(x => x.FedId == profile.FedId);
                events = world.Root.AllComponents.OfType<Game.GameTimeLimitedEventsComponent>().FirstOrDefault(x => x.FedId == profile.FedId);
                var unified = world.Root.AllComponents.OfType<Game.GameUnifiedStoreComponent>().FirstOrDefault(x => x.FedId == profile.FedId);
                if (store != null && store.IsInitialized && unified != null && unified.IsInitialized
                    && unified.Store.Count(x => x.Id.StartsWith("local-weapon-")) == 13
                    && events != null && events.GetInProgressEvents<Game.CustomBundleEvent>()
                    .Count(x => x.Id.StartsWith("local-weapon-") && x.Rewards.Count == 1) == 13) break;
                await Task.Delay(100, ct);
            }
            if (store == null || events == null) throw new InvalidOperationException("Weapon shop missing");
            await Task.Delay(500, ct);
            foreach (var offer in events.GetInProgressEvents<Game.CustomBundleEvent>().Where(x => x.Id.StartsWith("local-weapon-")))
                Record("NETWORK WEAPONS event=" + offer.Id + "; rewardType=" + offer.MainRewardType + "; rewards=" + offer.Rewards.Count);
            var bundleData = (System.Collections.Generic.Dictionary<string, object>)store.GetType().GetMethod("GetBundles").Invoke(store, null);
            var rows = ((System.Collections.IEnumerable)bundleData["bundles"]).Cast<System.Collections.Generic.Dictionary<string, object>>()
                .Where(x => ((string)x["m_id"]).StartsWith("local-weapon-")).ToList();
            Record("NETWORK WEAPONS UI rows=" + rows.Count + "; images=" + rows.Count(x => !string.IsNullOrEmpty(x["m_img"] as string)));
            if (rows.Count != 13 || rows.Any(x => string.IsNullOrEmpty(x["m_img"] as string))) throw new InvalidOperationException("Weapon offers or images missing");
            JObject catalog = JObject.Parse(File.ReadAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "..", "assets", "store", "catalog.json")));
            MethodInfo buy = store.GetType().GetMethod("BuyBundleRequest", BindingFlags.NonPublic | BindingFlags.Instance);
            Game.MercWeaponComponent component = world.GetGlobalComponent<Game.MercWeaponComponent>();
            MethodInfo equip = typeof(Game.MercWeaponComponent).GetMethod("EquipMercWeaponRequest", BindingFlags.NonPublic | BindingFlags.Instance);
            Game.MercsComponent mercs = world.GetGlobalComponent<Game.MercsComponent>();
            MethodInfo inventory = typeof(Game.MercsComponent).GetMethod("GetWeaponsListObjectsForMerc", BindingFlags.NonPublic | BindingFlags.Instance);
            foreach (JToken weapon in catalog["weapons"])
            {
                string id = weapon.Value<string>("id"), agentId = weapon.Value<string>("merc"), weaponId = weapon.Value<string>("weapon");
                Task seed = (Task)buy.Invoke(store, new object[] { "fixture-weapon-fragments-" + weaponId, 1, ct, null });
                await seed;
                object seedResult = seed.GetType().GetProperty("Result").GetValue(seed, null);
                if (seedResult.GetType().GetProperty("Result").GetValue(seedResult, null).ToString() != "NO_ERROR")
                    throw new InvalidOperationException("Original fragment fixture reward failed");
                await profile.ForceSaveProfile(ct);
                for (int i = 0; i < 100 && !profile.GetMerc(agentId).WeaponsFragments.ContainsKey(weaponId); i++) await Task.Delay(100, ct);
                int before = profile.HardCurrency;
                Task purchase = (Task)buy.Invoke(store, new object[] { id, 1, ct, null });
                await purchase;
                object result = purchase.GetType().GetProperty("Result").GetValue(purchase, null);
                string status = result.GetType().GetProperty("Result").GetValue(result, null).ToString();
                if (status != "NO_ERROR") throw new InvalidOperationException("Weapon purchase failed: " + id + "; result=" + status);
                await profile.ForceSaveProfile(ct);
                for (int i = 0; i < 100 && !profile.GetMerc(agentId).Weapons.Contains(weaponId); i++) await Task.Delay(100, ct);
                bool equipped = await (Task<bool>)equip.Invoke(component, new object[] { agentId, weaponId, ct, null });
                await profile.ForceSaveProfile(ct);
                for (int i = 0; i < 100 && profile.GetMerc(agentId).EquippedWeapon != weaponId; i++) await Task.Delay(100, ct);
                var agent = profile.GetMerc(agentId);
                var detail = (System.Collections.IEnumerable)inventory.Invoke(mercs, new object[] { agentId, profile });
                var displayed = detail.Cast<System.Collections.Generic.Dictionary<string, object>>().First(x => (string)x["weaponId"] == weaponId);
                Record("NETWORK WEAPONS purchased=" + id + "; result=" + status + "; cost=" + (before - profile.HardCurrency)
                    + "; equipped=" + equipped + "; inventoryOwned=" + displayed["acquired"] + "; fragments=" + agent.WeaponsFragments[weaponId]);
                if (!equipped || !agent.Weapons.Contains(weaponId) || !(bool)displayed["acquired"]
                    || agent.EquippedWeapon != weaponId || agent.WeaponsFragments[weaponId] != 7 || before - profile.HardCurrency != weapon.Value<int>("cost"))
                    throw new InvalidOperationException("Weapon equip/save/progress validation failed");
            }
            // The original bundle limit must reject a second purchase without spending.
            int balance = profile.HardCurrency;
            Task repeated = (Task)buy.Invoke(store, new object[] { "local-weapon-MercWeapon_1_2", 1, ct, null });
            await repeated;
            object repeatResult = repeated.GetType().GetProperty("Result").GetValue(repeated, null);
            string repeatStatus = repeatResult.GetType().GetProperty("Result").GetValue(repeatResult, null).ToString();
            await profile.ForceSaveProfile(ct);
            Record("NETWORK WEAPONS repeat=" + repeatStatus + "; balance=" + profile.HardCurrency);
            if (repeatStatus == "NO_ERROR" || balance != profile.HardCurrency) throw new InvalidOperationException("Repeated weapon purchase spent currency");
        }

        private static async Task ProbeLocalShop(World world, Game.PlayerProfileComponent profile, CancellationToken ct)
        {
            // This diagnostic may spend only the explicitly marked disposable fixture.
            if (profile.PlayerName != "SHOP TEST") throw new InvalidOperationException("Shop probe requires an isolated SHOP TEST profile.");
            OfflineStoreBase store = null;
            Game.GameUnifiedStoreComponent unified = null;
            for (int i = 0; i < 150; i++)
            {
                store = world.Root.AllComponents.OfType<OfflineStoreBase>().FirstOrDefault(x => x.FedId == profile.FedId);
                unified = world.Root.AllComponents.OfType<Game.GameUnifiedStoreComponent>().FirstOrDefault(x => x.FedId == profile.FedId);
                if (store != null && store.Data != null && unified != null && unified.Store.Count(x => x.Type == "Crates") >= 23) break;
                await Task.Delay(100, ct);
            }
            if (store == null || unified == null) throw new InvalidOperationException("Shop components missing; offline=" + (store != null) + "; unified=" + (unified != null));
            Record("NETWORK SHOP catalog items=" + store.Data.Items.Count + "; crates=" + unified.Store.Count(x => x.Type == "Crates"));
            object skins = store.GetType().GetMethod("GetMercsSkinsList").Invoke(store, null);
            Record("NETWORK SHOP skin UI rows=" + ((System.Collections.ICollection)skins).Count);
            var bundleData = (System.Collections.Generic.Dictionary<string, object>)store.GetType().GetMethod("GetBundles").Invoke(store, null);
            int bundleCount = ((System.Collections.ICollection)bundleData["bundles"]).Count;
            Record("NETWORK SHOP direct skin bundle UI rows=" + bundleCount);
            if (bundleCount == 0) throw new InvalidOperationException("Direct skin shop UI missing");
            int bundleImages = ((System.Collections.IEnumerable)bundleData["bundles"]).Cast<System.Collections.Generic.Dictionary<string, object>>()
                .Count(x => !string.IsNullOrEmpty(x["m_img"] as string));
            Record("NETWORK SHOP direct skin bundle images=" + bundleImages);
            if (bundleImages != bundleCount) throw new InvalidOperationException("Direct skin preview images missing");
            var events = world.Root.AllComponents.OfType<Game.GameTimeLimitedEventsComponent>().First(x => x.FedId == profile.FedId);
            MethodInfo crateObject = store.GetType().GetMethod("GetItemObject", new Type[] { typeof(Game.ShopCrateV2Event), typeof(Game.PlayerProfileComponent) });
            foreach (var evt in events.GetInProgressEvents<Game.ShopCrateV2Event>().Where(x => x.Id.StartsWith("local-shop-Crate_Event_")))
            {
                object data = crateObject.Invoke(store, new object[] { evt, profile });
                if (data == null) throw new InvalidOperationException("Cosmetic crate UI missing: " + evt.Id);
                Record("NETWORK SHOP cosmetic UI=" + evt.Id);
            }
            MethodInfo skinCrate = store.GetType().GetMethod("GetMercSkinCrate");
            var linkedCrate = (Game.ShopCrateV2Event)skinCrate.Invoke(store, new object[] { "1", "2", profile });
            Record("NETWORK SHOP inventory LOCK skin2 crate=" + (linkedCrate == null ? "missing" : linkedCrate.Id));
            if (linkedCrate == null || linkedCrate.CrateId != "Crate_Event_1") throw new InvalidOperationException("Inventory skin has no cosmetic box destination");
            MethodInfo buy = store.GetType().GetMethod("BuyItemRequest", BindingFlags.NonPublic | BindingFlags.Instance);
            foreach (string id in new [] { "local-skin-MercSkin_1_2", "local-shop-Crate_Event_1", "local-shop-Crate_Event_2", "local-shop-Crate_Event_3", "local-shop-Crate_Event_4", "local-shop-Crate_Event_5", "local-shop-Crate_DailyShop_Regular" })
            {
                int before = profile.HardCurrency;
                Task task = id.StartsWith("local-skin-")
                    ? (Task)store.GetType().GetMethod("BuyBundleRequest", BindingFlags.NonPublic | BindingFlags.Instance).Invoke(store, new object[] { id, 1, ct, null })
                    : (Task)buy.Invoke(store, new object[] { id, 1, "HardCurrency", Game.GameTrackingComponent.Screen.PROFILE_SCREEN, ct });
                await task;
                object result = task.GetType().GetProperty("Result").GetValue(task, null);
                object status = result.GetType().GetProperty("Result").GetValue(result, null);
                Record("NETWORK SHOP original purchase " + id + "; result=" + status);
                if (status.ToString() != "NO_ERROR") throw new InvalidOperationException("Shop purchase failed");
                var rewards = (System.Collections.IEnumerable)result.GetType().GetProperty("Rewards").GetValue(result, null);
                Record("NETWORK SHOP rewards " + id + "=" + string.Join(",", rewards.Cast<object>().Select(x => x.GetType().Name).ToArray()));
                await profile.ForceSaveProfile(ct);
                for (int i = 0; i < 100 && profile.HardCurrency == before; i++) await Task.Delay(100, ct);
                Record("NETWORK SHOP balance before=" + before + "; after=" + profile.HardCurrency);
            }
            Game.MercSkinsComponent component = world.GetGlobalComponent<Game.MercSkinsComponent>();
            MethodInfo equip = typeof(Game.MercSkinsComponent).GetMethod("EquipMercSkinRequest", BindingFlags.Instance | BindingFlags.NonPublic);
            bool equipped = await (Task<bool>)equip.Invoke(component, new object[] { "1", "2", ct, null });
            await profile.ForceSaveProfile(ct);
            Record("NETWORK SHOP equip=" + equipped + "; owned=" + profile.GetMerc("1").Skins.Contains("2"));
            if (!equipped) throw new InvalidOperationException("Skin equip failed");
        }

        private static async Task ClaimPendingMastery(World world, Game.PlayerProfileComponent profile, CancellationToken ct)
        {
            if (world.Client.CurrentClientLink.Id != "ts" || world.CurrentLevelPath != "Levels/Menus.level")
                throw new InvalidOperationException("Mastery probe requires the real synchronized TS.");
            Game.Merc.ShortDef merc = profile.GetMerc("1");
            if (merc == null || !merc.MasteryToClaim.Contains(2))
            {
                Record("NETWORK MASTERY no pending LOCK level 2 reward");
                return;
            }
            Game.MercsComponent component = world.Root.AllComponents.OfType<Game.MercsComponent>().FirstOrDefault();
            if (component == null) throw new InvalidOperationException("Mastery component unavailable.");
            MethodInfo request = typeof(Game.MercsComponent).GetMethod("ClaimMasteryRewardRequest", BindingFlags.Instance | BindingFlags.NonPublic);
            int before = profile.Credits;
            Task<Game.RequestRewardsResult> task = (Task<Game.RequestRewardsResult>)request.Invoke(component, new object[] { "1", 2, ct, null });
            Game.RequestRewardsResult result = await task;
            Record("NETWORK MASTERY original RPC result=" + result.Result + "; rewards=" + result.Rewards.Count);
            if (result.Result != Game.RequestResultEnum.NO_ERROR) throw new InvalidOperationException("Original mastery RPC rejected the claim.");
            await profile.ForceSaveProfile(ct);
            for (int i = 0; i < 100 && (profile.Credits == before || profile.GetMerc("1").MasteryToClaim.Contains(2)); ++i)
                await Task.Delay(100, ct);
            Record("NETWORK MASTERY saved; before=" + before + "; after=" + profile.Credits + "; pending=" + profile.GetMerc("1").MasteryToClaim.Contains(2));
            // Execute the same original RPC again: the server must not grant twice.
            Game.RequestRewardsResult repeated = await (Task<Game.RequestRewardsResult>)request.Invoke(component, new object[] { "1", 2, ct, null });
            await profile.ForceSaveProfile(ct);
            Record("NETWORK MASTERY repeat result=" + repeated.Result + "; rewards=" + repeated.Rewards.Count + "; credits=" + profile.Credits);
        }

        private static void ValidateRoomHost(Room room, Uri origin)
        {
            Func<string, bool> sameHost = host => host == origin.Host || (origin.IsLoopback && (host == "127.0.0.1" || host == "localhost"));
            if (!room.IsValid || room.ControllerPort != 51741 || room.LobbyPort != 51740 || !sameHost(room.ControllerHost) || !sameHost(room.LobbyHost))
                throw new InvalidOperationException("The room does not belong to the configured local or LAN host.");
        }

        private static async Task<Room> AcquireHostedRoom(Session session, Uri origin)
        {
            using (CancellationTokenSource timeout = CancellationTokenSource.CreateLinkedTokenSource(GameApplication.Instance.World.CancellationToken))
            using (FedRequestMessage request = new FedRequestMessage(new Uri(origin, "rooms/" + Uri.EscapeDataString(session.Federation.ClientId) + "/hosted_match"), session, "lobby"))
            {
                timeout.CancelAfter(20000);
                request.Method = System.Net.Http.HttpMethod.Post;
                request.Parameters.Add("server_type", "gs");
                JsonResponse response = await session.JsonRequest(request, timeout.Token);
                Room room = new Room(response.Token);
                ValidateRoomHost(room, origin);
                if (!LocalNetworking.HasPlayableSlot(room, session.FedId.Username))
                    throw new InvalidOperationException("The host returned an unavailable game room.");
                Record("NETWORK LOCAL MATCH acquired room=" + room.Id + "; host=" + origin.Host);
                return room;
            }
        }

        private static async Task<Room> FindHostedRoom(Session session, Uri origin)
        {
            DateTime deadline = DateTime.UtcNow.AddSeconds(30);
            do
            {
                using (CancellationTokenSource timeout = new CancellationTokenSource())
                using (FedRequestMessage request = MatchmakerApi.FindRooms(session, "gs", null, 64, origin.Host, origin.Port))
                {
                    timeout.CancelAfter(5000);
                    request.Scopes.Add("lobby");
                    JsonResponse response = await session.JsonRequest(request, timeout.Token);
                    JArray rooms = response.Token as JArray;
                    if (rooms == null) throw new InvalidOperationException("The host returned an invalid room list.");
                    foreach (JToken item in rooms)
                    {
                        Room room = new Room(item);
                        if (!LocalNetworking.HasPlayableSlot(room, session.FedId.Username)) continue;
                        ValidateRoomHost(room, origin);
                        Record("NETWORK discovered hosted room=" + room.Id + "; host=" + origin.Host);
                        return room;
                    }
                }
                await Task.Delay(1000);
            } while (DateTime.UtcNow < deadline);
            throw new InvalidOperationException("No available hosted game room was found. Start the host first.");
        }

        private static async void ObserveWorld(World world, string role)
        {
            try
            {
                string lastInitiationState = null;
                for (int i = 0; i < (IsInitiationMode() ? 720 : 120); ++i)
                {
                    await Task.Delay(5000);
                    Game.MultiplayerComponent multiplayer = world.GetGlobalComponent<Game.MultiplayerComponent>();
                    Game.GameplayComponent gameplay = world.GetGlobalComponent<Game.GameplayComponent>();
                    Game.GameMatchmakingComponent matchmaking = world.Matchmaking as Game.GameMatchmakingComponent;
                    if (IsInitiationMode())
                    {
                        Game.ProfileManagerComponent manager = world.GetGlobalComponent<Game.ProfileManagerComponent>();
                        Session session = world.Authentication.Session;
                        Game.PlayerProfileComponent profile = manager == null || session == null ? null : manager.GetPlayerProfile(session.FedId);
                        if (profile != null && profile.IsInitialized)
                        {
                            string state = "level=" + world.CurrentLevelPath + "; offlineVictories=" + profile.AllTimeOfflineVictories
                                + "; pvpActivated=" + profile.PVPActivated + "; lanMatches=" + profile.AllTimePVPMatches
                                + "; credits=" + profile.Credits + "; ftueRewardsClaimed=" + profile.FTUERewardsClaimedCount;
                            if (state != lastInitiationState) { Record(role + " INITIATION profile " + state); lastInitiationState = state; }
                        }
                    }
                    Record(role + " STATE level=" + world.CurrentLevelPath + "; sync=" + world.Synchronization.State + "; syncConnected=" + world.Synchronization.IsConnected + "; authority=" + world.Synchronization.IsServer + "; link=" + (world.Client.CurrentClientLink == null ? "missing" : world.Client.CurrentClientLink.Id) + "; offline=" + world.Client.Offline + "; players=" + (multiplayer == null ? -1 : multiplayer.Players.Count()) + "; active=" + (multiplayer == null ? -1 : multiplayer.ActivePlayersCount) + "; myPlayer=" + (multiplayer != null && multiplayer.MyPlayer != null) + "; profileReady=" + (multiplayer != null && multiplayer.MyPlayer != null && multiplayer.MyPlayer.Profile != null && multiplayer.MyPlayer.Profile.IsInitialized) + "; myCharacter=" + (multiplayer != null && multiplayer.MyCharacter != null) + "; mode=" + (gameplay == null ? "missing" : gameplay.GameMode.ToString()) + "; match=" + (gameplay == null || gameplay.CurrentMatch == null ? "missing" : gameplay.CurrentMatch.MatchState.ToString()) + "; initialized=" + (gameplay != null && gameplay.GameplayInitializedOnServer) + "; lobby=" + (matchmaking == null ? "missing" : matchmaking.CurrentLobbyState.ToString()));
                }
            }
            catch (Exception failure) { Record(role + " OBSERVATION ended: " + failure.Message); }
        }

        private static async Task StartHost()
        {
            try
            {
                Uri bootstrap = new Uri(GameApplication.Instance.Args.EnvironmentSwitcherUrl);
                if (!bootstrap.IsLoopback || bootstrap.Scheme != "http")
                    throw new InvalidOperationException("This host prototype requires a loopback HTTP bootstrap.");
                LocalAnubisManager.SuperCredential = new Credential("fed_id:local-server");
                LocalAnubisManager.SuperPassword = File.ReadAllText(Path.Combine(logDirectory, "host-secret.txt")).Trim();
                GameApplication.Instance.Args.SuperCredential = LocalAnubisManager.SuperCredential.ToString();
                GameApplication.Instance.Args.SuperPassword = LocalAnubisManager.SuperPassword;
                LocalAnubisManager.DefaultProtocol = Federation.Protocol.HTTP;
                LocalAnubisManager.InitialScopes = new System.Collections.Generic.List<string> { "auth", "auth_admin_ro", "lobby", "lobby_admin", "lobby_game_admin", "config", "storage_ro", "storage_admin" };
                // A process-local template override. Shared data files stay intact.
                TObject scene = TemplateManager.Default.LoadFileTemplate("SceneComponents.tx");
                TArray scopes = new TArray();
                foreach (string scope in LocalAnubisManager.InitialScopes) scopes.Add(new TValue(scope));
                scene.Node("/Authentication").SetNode("InitialScopesServer", scopes);
                // One human may start this local smoke test; the shipped default requires two.
                scene.Node("/Matchmaking").SetNode("MinPlayers", new TValue(1));
                TemplateManager.Default.SetTemplate("SceneComponents.tx", scene);
                await LocalAnubisManager.Start(CancellationToken.None);
                Record("HOST LISTENERS started=" + LocalAnubisManager.Started + "; lobby=" + LocalAnubisManager.Lobby.Port + "; finder=" + LocalAnubisManager.Finder.PublicPort);
            }
            catch (Exception exception)
            {
                Record("HOST ERROR " + exception);
            }
        }

        private static void Record(string message)
        {
            string path = Path.Combine(logDirectory, "host-secret.txt");
            string secret = File.Exists(path) ? File.ReadAllText(path).Trim() : null;
            using (Mutex gate = new Mutex(false, "Local\\MCVS_RESTORATION_PROBE_LOG"))
            {
                bool entered;
                try { entered = gate.WaitOne(2000); } catch (AbandonedMutexException) { entered = true; }
                if (!entered) return;
                try { File.AppendAllText(Path.Combine(logDirectory, "bridge.log"), DateTime.UtcNow.ToString("o") + " [pid=" + System.Diagnostics.Process.GetCurrentProcess().Id + "] " + RedactedWriter.Redact(message, secret) + Environment.NewLine); }
                finally { gate.ReleaseMutex(); }
            }
        }

        public static void ReportServerFailure(Exception exception)
        {
            Record("HOST CAUGHT FAILURE " + exception);
        }
        public static void ReportNetworkClose(string method)
        {
            Record("NETWORK CLOSE " + method + " " + Environment.StackTrace);
        }
    }

    internal sealed class RedactedWriter : TextWriter
    {
        private readonly TextWriter destination;
        private readonly string secret;
        private readonly StringBuilder pending = new StringBuilder();
        public RedactedWriter(TextWriter destination, string secret) { this.destination = destination; this.secret = secret; }
        public override Encoding Encoding { get { return destination.Encoding; } }
        public override void Write(char value)
        {
            if (value != '\n') { pending.Append(value); return; }
            string line = pending.ToString().TrimEnd('\r');
            pending.Length = 0;
            destination.WriteLine(Redact(line, secret));
        }
        public static string Redact(string line, string secret)
        {
            if (!string.IsNullOrEmpty(secret)) line = line.Replace(secret, "[redacted]");
            line = Regex.Replace(line, "((?:password|access_token|token)=)[^&\\s]*", "$1[redacted]", RegexOptions.IgnoreCase);
            line = Regex.Replace(line, "(\"(?:password|access_token|token)\"\\s*:\\s*\")[^\"]*(\")", "$1[redacted]$2", RegexOptions.IgnoreCase);
            line = Regex.Replace(line, "(?:local|ticket)\\.[A-Za-z0-9_-]{40,}", "[redacted]");
            return Regex.Replace(line, "(Bearer\\s+)[^\\s]+", "$1[redacted]", RegexOptions.IgnoreCase);
        }
        public override void Flush() { destination.Flush(); }
    }

    public static class LocalProfileCompatibility
    {
        // Used only at profile-version validation call sites; online sessions retain their identity.
        public static Credential ResolveCredential(Session session)
        {
            if (session != null) return session.FedId;
            if (GameApplication.Instance.Args.ServerLocation != ClientComponent.ServerLocation.None)
                throw new InvalidOperationException("A profile without a session requires local server location None.");
            return GameApplication.Instance.World.Authentication.AnonymousCredential;
        }
    }

    public static class HostCompatibility
    {
        public static GameApplication.Arguments RoomArguments(string arguments)
        {
            GameApplication.Arguments original = GameApplication.Instance.Args;
            GameApplication.Arguments room = GameApplication.Arguments.FromString(arguments);
            room.EnvironmentSwitcherUrl = original.EnvironmentSwitcherUrl;
            room.DefaultProtocol = original.DefaultProtocol;
            room.DataCenter = original.DataCenter;
            room.DeviceId = original.DeviceId;
            room.SuperCredential = original.SuperCredential;
            room.SuperPassword = original.SuperPassword;
            room.Server = original.Server;
            room.Headless = original.Headless;
            room.IgnoreDlcUpdate = original.IgnoreDlcUpdate;
            room.LocalAnubisHost = original.LocalAnubisHost;
            room.LocalAnubisLobbyPort = original.LocalAnubisLobbyPort;
            room.LocalAnubisControllerPort = original.LocalAnubisControllerPort;
            room.LocalAnubisFinderPort = original.LocalAnubisFinderPort;
            return room;
        }
    }
}
