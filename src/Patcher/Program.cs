using Mono.Cecil;
using Mono.Cecil.Cil;
using System.Security.Cryptography;
using System.Text.Json;

try
{
if (args.Length < 1 || args.Length > 2) throw new ArgumentException("Usage: Patcher <workspace> [host]");
string root = Path.GetFullPath(args[0]);
if (args.Length == 2)
{
    if (args[1] == "network") { PatchNetworkDiagnostics(root); return; }
    if (args[1] != "host") throw new ArgumentException("Unknown target");
    PatchHost(root);
    return;
}
string client = Path.Combine(root, "client");
string backup = Path.Combine(root, "research", "backups", "Game.dll.original");
Directory.CreateDirectory(Path.GetDirectoryName(backup)!);
if (!File.Exists(backup)) File.Copy(Path.Combine(client, "Game.dll"), backup);
string hash = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(backup))).ToLowerInvariant();
if (hash != "7459eea9478df895257c1470888bb2b96666d71c892eb9a50783f2a1a946bf9d")
    throw new InvalidOperationException("Unsupported game build; original hash differs.");
using var resolver = new DefaultAssemblyResolver();
resolver.AddSearchDirectory(client);
resolver.AddSearchDirectory(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "Microsoft.NET", "Framework", "v4.0.30319"));
var reader = new ReaderParameters { AssemblyResolver = resolver };
using var module = ModuleDefinition.ReadModule(backup, reader);
using var bridge = ModuleDefinition.ReadModule(Path.Combine(client, "EngineBridge.dll"), reader);
var helper = bridge.GetType("EngineBridge.LocalProfileCompatibility").Methods.Single(m => m.Name == "ResolveCredential");
var reference = module.ImportReference(helper);
var profile = module.GetType("Game.ProfileManagerComponent");
var state = profile.NestedTypes.Single(t => t.Name.StartsWith("<ValidateProfileVersion>"));
var method = state.Methods.Single(m => m.Name == "MoveNext");
var calls = method.Body.Instructions.Where(i => i.Operand is MethodReference r && r.Name == "get_FedId" && r.DeclaringType.FullName == "Gameloft.OnlinePlatform.Session").ToArray();
if (calls.Length != 4) throw new InvalidOperationException("Expected four Session.FedId profile-validation calls; found " + calls.Length);
var changedOffsets = calls.Select(i => i.Offset).ToArray();
foreach (var call in calls) { call.OpCode = OpCodes.Call; call.Operand = reference; }
GameplayCompatibilityPatch.Apply(module);
LocalMatchmakingPatch.Apply(module, bridge);
string destination = Path.Combine(client, "Game.dll");
string temporary = Path.Combine(root, "research", "Game.patched.dll");
module.Write(temporary);
// Reopen the output and prove that every replacement resolved to the expected helper signature.
using var check = ModuleDefinition.ReadModule(temporary, reader);
GameplayCompatibilityPatch.Verify(check);
LocalMatchmakingPatch.Verify(check);
var checkedMethod = check.GetType("Game.ProfileManagerComponent").NestedTypes.Single(t => t.Name.StartsWith("<ValidateProfileVersion>")).Methods.Single(m => m.Name == "MoveNext");
int count = checkedMethod.Body.Instructions.Count(i => i.Operand is MethodReference r && r.FullName == reference.FullName);
if (count != calls.Length) throw new InvalidOperationException("Patch verification failed.");
File.Copy(temporary, destination, true);
var record = new { status = "experimental-runtime-pending", original_sha256 = hash, patched_sha256 = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(destination))).ToLowerInvariant(), method = method.FullName, replacements = count, original_il_offsets = changedOffsets, helper = reference.FullName, backup };
string json = JsonSerializer.Serialize(record, new JsonSerializerOptions { WriteIndented = true });
File.WriteAllText(Path.Combine(root, "research", "managed-patch.json"), json);
Console.WriteLine(json);
}
catch (Exception exception)
{
    Console.Error.WriteLine(exception);
    Environment.ExitCode = 1;
}

static void PatchHost(string root)
{
    string host = Path.Combine(root, "host");
    string original = Path.Combine(root, "research", "backups", "Gameloft.Engine.dll.original");
    if (!File.Exists(original)) File.Copy(Path.Combine(root, "client", "Gameloft.Engine.dll"), original);
    string hash = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(original))).ToLowerInvariant();
    if (hash != "e38e7eeab9a22e89b5b5c67b1a7c8452205d5a224b22d69ae84405fc19cb4785")
        throw new InvalidOperationException("Unsupported engine build");
    string framework = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "Microsoft.NET", "Framework", "v4.0.30319");
    using var resolver = new DefaultAssemblyResolver();
    resolver.AddSearchDirectory(host);
    resolver.AddSearchDirectory(framework);
    var reader = new ReaderParameters { AssemblyResolver = resolver };
    using var engine = ModuleDefinition.ReadModule(original, reader);
    using var system = ModuleDefinition.ReadModule(Path.Combine(framework, "System.dll"), reader);
    var server = engine.GetType("Gameloft.Engine.LocalAnubis.BaseServer");
    var getter = server.Methods.Single(m => m.Name == "get_Port");
    if (getter.Body.Instructions.Count != 2 || getter.Body.Instructions[0].OpCode != OpCodes.Ldc_I4_0)
        throw new InvalidOperationException("Expected the known constant-zero port getter");
    var listener = server.Methods.Single(m => m.Name == "get_Listener");
    var endpoint = system.GetType("System.Net.Sockets.TcpListener").Methods.Single(m => m.Name == "get_LocalEndpoint");
    var ip = system.GetType("System.Net.IPEndPoint");
    var port = ip.Methods.Single(m => m.Name == "get_Port");
    getter.Body.Instructions.Clear();
    var il = getter.Body.GetILProcessor();
    il.Emit(OpCodes.Ldarg_0);
    il.Emit(OpCodes.Call, listener);
    il.Emit(OpCodes.Callvirt, engine.ImportReference(endpoint));
    il.Emit(OpCodes.Castclass, engine.ImportReference(ip));
    il.Emit(OpCodes.Callvirt, engine.ImportReference(port));
    il.Emit(OpCodes.Ret);
    var lobby = engine.GetType("Gameloft.Engine.LocalAnubis.Lobby");
    var roomKeys = lobby.Methods.Where(m => m.HasBody).SelectMany(m => m.Body.Instructions)
        .Where(i => i.OpCode == OpCodes.Ldstr && i.Operand is string s && (s == "created " || s == "launch_date ")).ToArray();
    if (roomKeys.Length != 2) throw new InvalidOperationException("Expected the two known room timestamp keys");
    foreach (var instruction in roomKeys) instruction.Operand = ((string)instruction.Operand).TrimEnd();
    using var bridge = ModuleDefinition.ReadModule(Path.Combine(host, "EngineBridge.dll"), reader);
    var closeReport = engine.ImportReference(bridge.GetType("EngineBridge.Class1").Methods.Single(m => m.Name == "ReportNetworkClose"));
    foreach (string closeType in new[] { "Gameloft.Engine.Connection", "Gameloft.Engine.TcpSocket" })
    {
        var closeMethod = engine.GetType(closeType).Methods.Single(m => m.Name == "Close" && m.Parameters.Count == 0);
        var closeIl = closeMethod.Body.GetILProcessor();
        var closeFirst = closeMethod.Body.Instructions[0];
        closeIl.InsertBefore(closeFirst, closeIl.Create(OpCodes.Ldstr, closeMethod.FullName));
        closeIl.InsertBefore(closeFirst, closeIl.Create(OpCodes.Call, closeReport));
    }
    var report = engine.ImportReference(bridge.GetType("EngineBridge.Class1").Methods.Single(m => m.Name == "ReportServerFailure"));
    var addClient = engine.GetType("Gameloft.Engine.ServerManager").NestedTypes.Single(t => t.Name.StartsWith("<_AddClientAsync>")).Methods.Single(m => m.Name == "MoveNext");
    var catches = addClient.Body.ExceptionHandlers.Where(h => h.CatchType?.FullName == "System.Exception" && h.HandlerStart.OpCode == OpCodes.Pop).ToArray();
    if (catches.Length != 1) throw new InvalidOperationException("Expected one discarded server-creation exception; found " + catches.Length);
    foreach (var handler in catches) { handler.HandlerStart.OpCode = OpCodes.Call; handler.HandlerStart.Operand = report; }
    var roomArguments = engine.ImportReference(bridge.GetType("EngineBridge.HostCompatibility").Methods.Single(m => m.Name == "RoomArguments"));
    var connect = engine.GetType("Gameloft.Engine.LocalAnubis.Controller").NestedTypes.Single(t => t.Name.StartsWith("<DoConnectGame>")).Methods.Single(m => m.Name == "MoveNext");
    var parse = connect.Body.Instructions.Single(i => i.Operand is MethodReference r && r.Name == "FromString" && r.DeclaringType.FullName == "Gameloft.Engine.GameApplication/Arguments");
    parse.OpCode = OpCodes.Call;
    parse.Operand = roomArguments;
    LobbySecurityPatch.Apply(engine, bridge);
    var publicHost = engine.GetType("Gameloft.Engine.LocalAnubisManager").Methods.Single(m => m.Name == "GetPublicHost");
    publicHost.Body = new MethodBody(publicHost);
    var publicHostIl = publicHost.Body.GetILProcessor();
    publicHostIl.Emit(OpCodes.Call, engine.ImportReference(bridge.GetType("EngineBridge.LocalNetworking").Methods.Single(m => m.Name == "PublicHost")));
    publicHostIl.Emit(OpCodes.Ret);
    var enetState = engine.GetType("Gameloft.Engine.Connection").NestedTypes.Single(t => t.Name.StartsWith("<ProcessStartEnetSocket>"));
    var enetCalls = enetState.Methods.Single(m => m.Name == "MoveNext").Body.Instructions.Where(i => i.Operand is MethodReference r && r.Name == "StartServer" && r.DeclaringType.FullName == "Gameloft.Engine.EnetSocket").ToArray();
    if (enetCalls.Length != 2) throw new InvalidOperationException("Expected two ENet server-start callsites.");
    var enetHelper = engine.ImportReference(bridge.GetType("EngineBridge.LocalNetworking").Methods.Single(m => m.Name == "StartEnetServer"));
    foreach (var enetCall in enetCalls) { enetCall.OpCode = OpCodes.Call; enetCall.Operand = enetHelper; }
    KeepAliveUnitsPatch.Apply(engine);
    string temporary = Path.Combine(root, "research", "Engine.host.patched.dll");
    engine.Write(temporary);
    using var check = ModuleDefinition.ReadModule(temporary, reader);
    LobbySecurityPatch.Verify(check);
    KeepAliveUnitsPatch.Verify(check);
    if (check.GetType(server.FullName).Methods.Single(m => m.Name == "get_Port").Body.Instructions.Count != 6)
        throw new InvalidOperationException("Host patch verification failed");
    File.Copy(temporary, Path.Combine(host, "Gameloft.Engine.dll"), true);
    var record = new { status = "experimental-runtime-pending", original_sha256 = hash, patched_sha256 = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(temporary))).ToLowerInvariant(), method = getter.FullName, change = "Return bound port; correct room timestamp keys; preserve room startup context; bind verified identities and authorize room operations; advertise configured private LAN host; allocate LAN UDP in 51742-51749", room_key_replacements = roomKeys.Length, diagnostic_exception_handlers = catches.Length, lobby_security_hooks = 3, enet_callsite_replacements = enetCalls.Length, public_host_helper = "EngineBridge.LocalNetworking.PublicHost", backup = original };
    string json = JsonSerializer.Serialize(record, new JsonSerializerOptions { WriteIndented = true });
    File.WriteAllText(Path.Combine(root, "research", "host-managed-patch.json"), json);
    Console.WriteLine(json);
    PatchHeadlessClient(root, host, engine, reader);
}

static void PatchNetworkDiagnostics(string root)
{
    string target = Path.Combine(root, "network-client");
    string original = Path.Combine(root, "research", "backups", "Gameloft.Engine.dll.original");
    if (Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(original))).ToLowerInvariant() != "e38e7eeab9a22e89b5b5c67b1a7c8452205d5a224b22d69ae84405fc19cb4785") throw new InvalidOperationException("Unsupported engine build");
    using var resolver = new DefaultAssemblyResolver();
    resolver.AddSearchDirectory(target);
    var reader = new ReaderParameters { AssemblyResolver = resolver };
    using var engine = ModuleDefinition.ReadModule(original, reader);
    using var bridge = ModuleDefinition.ReadModule(Path.Combine(target, "EngineBridge.dll"), reader);
    var report = engine.ImportReference(bridge.GetType("EngineBridge.Class1").Methods.Single(m => m.Name == "ReportNetworkClose"));
    foreach (string name in new[] { "Gameloft.Engine.Connection", "Gameloft.Engine.TcpSocket" })
    {
        var method = engine.GetType(name).Methods.Single(m => m.Name == "Close" && m.Parameters.Count == 0);
        var il = method.Body.GetILProcessor();
        var first = method.Body.Instructions[0];
        il.InsertBefore(first, il.Create(OpCodes.Ldstr, method.FullName));
        il.InsertBefore(first, il.Create(OpCodes.Call, report));
    }
    string temporary = Path.Combine(root, "research", "Engine.network.patched.dll");
    engine.Write(temporary);
    using var check = ModuleDefinition.ReadModule(temporary, reader);
    if (check.GetType("Gameloft.Engine.Connection").Methods.Single(m => m.Name == "Close" && m.Parameters.Count == 0).Body.Instructions[1].Operand is not MethodReference r || r.Name != "ReportNetworkClose") throw new InvalidOperationException("Network diagnostic verification failed");
    File.Copy(temporary, Path.Combine(target, "Gameloft.Engine.dll"), true);
}

static void PatchHeadlessClient(string root, string host, ModuleDefinition engine, ReaderParameters reader)
{
    string original = Path.Combine(root, "research", "backups", "Game.dll.original");
    using var game = ModuleDefinition.ReadModule(original, reader);
    var client = game.GetType("Game.GameClientComponent");
    var world = game.ImportReference(engine.GetType("Gameloft.Engine.Component").Methods.Single(m => m.Name == "get_World"));
    var headless = game.ImportReference(engine.GetType("Gameloft.Engine.World").Methods.Single(m => m.Name == "get_Headless"));
    var targets = new Dictionary<string, string[]> {
        ["Game.GameClientComponent"] = new[] { "OnCreate", "OnStart", "OnStop" },
        ["Game.InputSettingsComponent"] = new[] { "OnStart", "OnStop" }
    };
    foreach (var target in targets)
    foreach (string name in target.Value)
    {
        var method = game.GetType(target.Key).Methods.Single(m => m.Name == name);
        var baseCall = method.Body.Instructions.Single(i => i.OpCode == OpCodes.Call && i.Operand is MethodReference r && r.Name == name && (r.DeclaringType.FullName == "Gameloft.Engine.ClientComponent" || r.DeclaringType.FullName == "Gameloft.Engine.Component"));
        var next = baseCall.Next;
        var il = method.Body.GetILProcessor();
        var guard = new List<Instruction> { il.Create(OpCodes.Ldarg_0), il.Create(OpCodes.Call, world), il.Create(OpCodes.Callvirt, headless), il.Create(OpCodes.Brfalse, next) };
        if (target.Key == "Game.InputSettingsComponent" && name == "OnStart")
        {
            guard.Add(il.Create(OpCodes.Ldarg_0));
            guard.Add(il.Create(OpCodes.Ldc_I4_0));
            guard.Add(il.Create(OpCodes.Call, game.ImportReference(engine.GetType("Gameloft.Engine.Component").Methods.Single(m => m.Name == "set_Enabled"))));
        }
        guard.Add(il.Create(OpCodes.Ret));
        foreach (var instruction in guard)
        {
            il.InsertAfter(baseCall, instruction);
            baseCall = instruction;
        }
    }
    GameplayCompatibilityPatch.Apply(game);
    string temporary = Path.Combine(root, "research", "Game.host.patched.dll");
    game.Write(temporary);
    using var check = ModuleDefinition.ReadModule(temporary, reader);
    GameplayCompatibilityPatch.Verify(check);
    foreach (var target in targets)
    foreach (string name in target.Value)
        if (!check.GetType(target.Key).Methods.Single(m => m.Name == name).Body.Instructions.Any(i => i.Operand is MethodReference r && r.Name == "get_Headless"))
            throw new InvalidOperationException("Headless client guard verification failed: " + name);
    File.Copy(temporary, Path.Combine(host, "Game.dll"), true);
    var record = new { status = "experimental-runtime-pending", change = "Keep base lifecycle, skip GameClient UI/input and disable InputSettings in headless worlds", lifecycle_methods = targets, patched_sha256 = Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(temporary))).ToLowerInvariant(), backup = original };
    File.WriteAllText(Path.Combine(root, "research", "host-game-patch.json"), JsonSerializer.Serialize(record, new JsonSerializerOptions { WriteIndented = true }));
}
