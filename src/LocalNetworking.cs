using System;
using System.IO;
using System.Net;
using System.Linq;
using Gameloft.Engine;
using Gameloft.OnlinePlatform;
using Newtonsoft.Json.Linq;

namespace EngineBridge
{
    public static class LocalNetworking
    {
        private static JObject settings;
        private static JObject Settings
        {
            get
            {
                if (settings != null) return settings;
                string path = Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "..", "research", "runtime", "network-settings.json"));
                settings = File.Exists(path) ? JObject.Parse(File.ReadAllText(path)) : new JObject();
                string mode = (string)settings["mode"] ?? "local";
                if (mode != "local" && mode != "lan") throw new InvalidOperationException("Unknown local networking mode.");
                if (mode == "lan" && !IsPrivateIPv4((string)settings["advertise_host"])) throw new InvalidOperationException("LAN hosting requires a private IPv4 address.");
                return settings;
            }
        }
        public static bool IsPrivateIPv4(string host)
        {
            IPAddress address;
            if (!IPAddress.TryParse(host, out address)) return false;
            byte[] b = address.GetAddressBytes();
            return b.Length == 4 && (b[0] == 10 || b[0] == 25 || b[0] == 26 || (b[0] == 172 && b[1] >= 16 && b[1] <= 31) || (b[0] == 192 && b[1] == 168));
        }
        public static bool IsSupportedOrigin(Uri address)
        {
            return address.Scheme == "http" && (address.IsLoopback || IsPrivateIPv4(address.Host)) && string.IsNullOrEmpty(address.UserInfo) && address.AbsolutePath == "/" && string.IsNullOrEmpty(address.Query) && string.IsNullOrEmpty(address.Fragment);
        }
        public static string PublicHost()
        {
            return (string)Settings["mode"] == "lan" ? (string)Settings["advertise_host"] : "127.0.0.1";
        }
        public static bool HasPlayableSlot(Room room, string account)
        {
            if (room.ServerType != "gs" || !room.GameStarted || room.GetAttributeOrDefault("_matchOver", 0) == 1) return false;
            if (room.Members.Any(user => user.FedId.Username == account)) return true;
            if (room.Members.Count(user => user.FedId.Username != "local-server" && !user.GetAttributeOrDefault("_isSpectator", false)) >= 8) return false;
            return !room.Full || (room.Reservations != null && room.Reservations.Contains("bot"));
        }
        public static bool StartEnetServer(EnetSocket socket, uint connections, int originalPort, uint channels)
        {
            if ((string)Settings["mode"] != "lan") return socket.StartServer(connections, originalPort, channels);
            for (int port = 51742; port <= 51749; ++port)
                if (socket.StartServer(connections, port, channels)) return true;
            return false;
        }
    }
}
