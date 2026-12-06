using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Threading;
using System.Threading.Tasks;
using Gameloft.Engine;
using Gameloft.Engine.LocalAnubis;
using Gameloft.OnlinePlatform;
using Gameloft.Util;
using Newtonsoft.Json.Linq;

namespace EngineBridge
{
    public static class LobbyAuthorization
    {
        private sealed class Principal
        {
            public readonly string Account;
            public readonly string Credential;
            public readonly string ClientId;
            public readonly bool Admin;
            public Principal(JObject claims)
            {
                Account = (string)claims["account"];
                Credential = (string)claims["credential"];
                ClientId = (string)claims["client_id"];
                HashSet<string> scopes = new HashSet<string>(((string)claims["scope"] ?? "").Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries), StringComparer.Ordinal);
                Admin = scopes.Contains("lobby_admin");
                if (string.IsNullOrEmpty(Account) || Credential != "fed_id:" + Account || string.IsNullOrEmpty(ClientId)
                    || (!Admin && !scopes.Contains("lobby")))
                    throw new ArgumentException("A verified lobby identity is required.");
            }
        }

        private static readonly ConditionalWeakTable<BaseServer.ConnectionContext, Principal> principals = new ConditionalWeakTable<BaseServer.ConnectionContext, Principal>();
        private static readonly HashSet<string> identityFields = new HashSet<string>(new[] { "credential", "fed_id", "client_id", "account", "scope", "scopes", "role", "is_admin", "admin", "actor", "actor_role" }, StringComparer.Ordinal);
        private static readonly HashSet<string> structuralRoomFields = new HashSet<string>(new[] { "id", "owner", "members", "client_id", "lobby_host", "lobby_tcp_port", "controller_host", "controller_tcp_port", "server_type", "created", "launch_date", "game_started", "pid", "capacity", "member_count", "available_slots", "full", "empty", "reservations", "_local" }, StringComparer.Ordinal);
        private static readonly HashSet<string> actions = new HashSet<string>(new[] { "create room", "create team room", "join room", "get room info", "update room", "update user", "launch game", "get game controller", "leave room", "delete room", "reserve", "remove reservation", "connect game" }, StringComparer.Ordinal);

        private static Session SessionOf(object server)
        {
            PropertyInfo property = server.GetType().GetProperty("Session", BindingFlags.Instance | BindingFlags.NonPublic);
            if (property == null) throw new MissingMemberException("Local Anubis Session");
            return (Session)property.GetValue(server, null);
        }

        private static JObject Reply(string action, bool success, string reason)
        {
            JObject reply = new JObject();
            reply["action"] = action ?? "";
            reply["success"] = success;
            if (reason != null) reply["reason"] = reason;
            return reply;
        }

        private static RoomUser BoundUser(Principal principal, JObject metadata)
        {
            JObject user = new JObject();
            foreach (KeyValuePair<string, JToken> field in metadata)
            {
                if (!identityFields.Contains(field.Key) && field.Key != "access_token" && field.Key != "action"
                    && field.Key != "username" && field.Key != "override_ip_geolocation" && field.Key != "nonce_type")
                    user[field.Key] = field.Value.DeepClone();
            }
            if (metadata["username"] != null) user["name"] = metadata["username"].DeepClone();
            user["credential"] = principal.Credential;
            user["fed_id"] = principal.Account;
            user["client_id"] = principal.ClientId;
            return new RoomUser(user);
        }

        public static async Task<JObject> SecureLogin(BaseServer server, BaseServer.ConnectionContext context, JObject request, JObject response, CancellationToken ct)
        {
            if (context == null || request == null || context.Room != null || context.GameConnected)
                return Reply("login", false, "Login cannot replace an active room identity.");
            principals.Remove(context);
            context.RoomUser = null;
            try
            {
                string ticket = (string)request["access_token"];
                if (string.IsNullOrEmpty(ticket)) return Reply("login", false, "A login ticket is required.");
                JObject claims = await SessionOf(server).Verify(ticket, "LocalAnubisNonce", (Credential)"system:Anubis", ct);
                ct.ThrowIfCancellationRequested();
                if (claims == null) return Reply("login", false, "Invalid login ticket.");
                Principal principal = new Principal(claims);
                context.RoomUser = BoundUser(principal, request);
                principals.Add(context, principal);
                return Reply("login", true, null);
            }
            catch (OperationCanceledException) { throw; }
            catch (Exception) { return Reply("login", false, "Invalid login ticket."); }
        }

        public static async Task<RoomUser> SecureFinderUser(FinderHTTPMessageHandler handler, NameValueCollection query, CancellationToken ct)
        {
            string token = query.GetMandatory<string>("access_token").UnescapeDataString();
            JObject claims = await SessionOf(handler).Verify(token, ct);
            ct.ThrowIfCancellationRequested();
            if (claims == null) throw new ArgumentException("A verified lobby identity is required.", "access_token");
            Principal principal = new Principal(claims);
            string metadata = query.GetOptional<string>("user", null);
            return BoundUser(principal, string.IsNullOrEmpty(metadata) ? new JObject() : JObject.Parse(metadata.UnescapeDataString()));
        }

        private static bool Owner(Room room, Principal principal)
        {
            return room.Owner != null && room.Owner.FedId.Username == principal.Account;
        }

        private static RoomUser Member(Room room, Principal principal)
        {
            return room.GetMember(new Credential(CredentialType.fed_id, principal.Account));
        }

        private static bool SameIdentityFields(JObject request, RoomUser target)
        {
            foreach (string name in identityFields)
            {
                JToken value = request[name];
                if (value == null || name == "credential") continue; // credential selects the target user.
                string expected = name == "fed_id" || name == "account" ? target.FedId.Username : name == "client_id" ? target.ClientId : null;
                if (expected == null || value.Type != JTokenType.String || (string)value != expected) return false;
            }
            return true;
        }

        private static async Task<JObject> BindExistingMember(BaseServer server, BaseServer.ConnectionContext context, Room room, CancellationToken ct)
        {
            GameConfig config = await GameConfig.FindGame(SessionOf(server), room.ServerType, ct);
            ct.ThrowIfCancellationRequested();
            context.SetContext(room, config);
            context.ConfigureCurrentSocket();
            room.LastActivityTime = DateTime.UtcNow;
            return Reply("join room", true, null);
        }

        public static Task<JObject> DispatchRequest(BaseServer server, BaseServer.ConnectionContext context, JObject request, CancellationToken ct)
        {
            string action = request == null ? null : (string)request["action"];
            if (action == "login") return SecureLogin(server, context, request, null, ct);
            Principal principal;
            if (context == null || !principals.TryGetValue(context, out principal) || context.RoomUser == null)
                return Task.FromResult(Reply(action, false, "Login required."));
            if (!actions.Contains(action)) return Task.FromResult(Reply(action, false, "Unsupported action."));
            // Keep protocol metadata, but bind authority and identity to verified claims.
            context.RoomUser.Credential = principal.Credential;
            context.RoomUser.FedId = new Credential(CredentialType.fed_id, principal.Account);
            context.RoomUser.ClientId = principal.ClientId;
            if (action == "create room" || action == "create team room")
            {
                foreach (KeyValuePair<string, JToken> field in request)
                {
                    if (field.Key != "capacity" && field.Key != "server_type" && (structuralRoomFields.Contains(field.Key) || field.Key == "room_id" || identityFields.Contains(field.Key)))
                        return Task.FromResult(Reply(action, false, "Reserved room field."));
                }
            }
            else
            {
                Room room = LocalAnubisManager.Lobby.GetRoom((string)request["room_id"]);
                if (room == null) return Task.FromResult(Reply(action, false, "Room not found."));
                if (room.ClientId != principal.ClientId) return Task.FromResult(Reply(action, false, "Client identity mismatch."));
                bool owner = Owner(room, principal);
                RoomUser member = Member(room, principal);
                if (action == "join room")
                {
                    if (room.ServerType == "gs" && room.GetAttributeOrDefault("_matchOver", 0) == 1) return Task.FromResult(Reply(action, false, "Match already finished."));
                    if (member != null) return BindExistingMember(server, context, room, ct);
                    if (room.MemberCount >= room.Capacity) return Task.FromResult(Reply(action, false, "Room full."));
                    if (room.ServerType == "gs")
                    {
                        if ((room.GameStarted && !LocalNetworking.HasPlayableSlot(room, principal.Account)) || room.Members.Count(user => user.FedId.Username != "local-server" && !user.GetAttributeOrDefault("_isSpectator", false)) >= 8)
                            return Task.FromResult(Reply(action, false, "No playable slot available."));
                        // Original Multiplayer.AddPlayerConnection replaces one SpawnedAsAI
                        // participant. Consume its reserved slot, preserving human reservations.
                        if (room.Reservations != null && room.Reservations.Contains("bot")) room.RemoveReservations("bot", 1);
                    }
                }
                else if (action == "connect game" || action == "get game controller")
                {
                    if (member == null && !principal.Admin) return Task.FromResult(Reply(action, false, "Room membership required."));
                }
                else if (action == "leave room" || action == "update user")
                {
                    string credential = (string)request["credential"];
                    RoomUser target = credential == null ? member : room.GetMember((Credential)credential);
                    if (target == null) return Task.FromResult(Reply(action, false, "Room member not found."));
                    if (target.FedId.Username != principal.Account && !owner && !principal.Admin)
                        return Task.FromResult(Reply(action, false, "Room owner permission required."));
                    if (action == "update user" && !SameIdentityFields(request, target))
                        return Task.FromResult(Reply(action, false, "Verified identity cannot be changed."));
                }
                else if (action != "get room info")
                {
                    if (!owner && !principal.Admin) return Task.FromResult(Reply(action, false, "Room owner permission required."));
                    if (action == "update room" && request.Properties().Any(p => structuralRoomFields.Contains(p.Name) || identityFields.Contains(p.Name)))
                        return Task.FromResult(Reply(action, false, "Reserved room field."));
                }
            }
            // Invoke the original runtime override; only ProcessMessage's callsite is patched.
            MethodInfo original = server.GetType().GetMethod("ProcessRequest", BindingFlags.Instance | BindingFlags.NonPublic);
            if (original == null) throw new MissingMemberException("Local Anubis ProcessRequest");
            return (Task<JObject>)original.Invoke(server, new object[] { context, request, ct });
        }
    }
}
