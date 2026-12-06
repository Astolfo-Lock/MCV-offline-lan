using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

namespace EngineBridge
{
    // Passive observer in the owned host process; preserves exception handling behavior.
    internal static class NativeCrashObserver
    {
        [UnmanagedFunctionPointer(CallingConvention.Winapi)]
        private delegate int Handler(IntPtr pointers);
        private static Handler callback;
        private static string directory;
        private static int capturing;

        [StructLayout(LayoutKind.Sequential, Pack = 4)]
        private struct DumpException
        {
            public uint ThreadId;
            public IntPtr ExceptionPointers;
            [MarshalAs(UnmanagedType.Bool)] public bool ClientPointers;
        }
        [DllImport("kernel32.dll")] private static extern IntPtr AddVectoredExceptionHandler(uint first, Handler handler);
        [DllImport("kernel32.dll")] private static extern IntPtr GetCurrentProcess();
        [DllImport("kernel32.dll")] private static extern uint GetCurrentProcessId();
        [DllImport("kernel32.dll")] private static extern uint GetCurrentThreadId();
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] private static extern bool GetModuleHandleEx(uint flags, IntPtr address, out IntPtr module);
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] private static extern uint GetModuleFileName(IntPtr module, StringBuilder name, uint length);
        [DllImport("dbghelp.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool MiniDumpWriteDump(IntPtr process, uint pid, IntPtr file, uint type, ref DumpException info, IntPtr user, IntPtr callbacks);

        public static void Install(string outputDirectory)
        {
            directory = outputDirectory;
            Directory.CreateDirectory(directory);
            callback = Observe;
            if (AddVectoredExceptionHandler(1, callback) == IntPtr.Zero)
                throw new InvalidOperationException("Unable to install the host crash observer.");
        }

        private static int Observe(IntPtr pointers)
        {
            IntPtr exception = Marshal.ReadIntPtr(pointers);
            uint code = unchecked((uint)Marshal.ReadInt32(exception));
            if (code != 0xc0000005) return 0;
            try
            {
                IntPtr address = Marshal.ReadIntPtr(exception, 12); // This bridge and target are x86.
                IntPtr module;
                StringBuilder filename = new StringBuilder(2048);
                GetModuleHandleEx(6, address, out module);
                if (module != IntPtr.Zero) GetModuleFileName(module, filename, (uint)filename.Capacity);
                string moduleName = Path.GetFileName(filename.ToString());
                if (moduleName != "NativeEngine.dll" && moduleName != "nativegame.dll" && moduleName != "ModernCombatVersus.exe") return 0;
                if (Interlocked.Exchange(ref capturing, 1) != 0) return 0;
                string stem = Path.Combine(directory, "native-fault-" + GetCurrentProcessId());
                string details = "exception=0x" + code.ToString("x8") + "\naddress=0x" + address.ToInt32().ToString("x8") + "\nmodule=" + filename + "\nrva=0x" + (address.ToInt32() - module.ToInt32()).ToString("x") + "\nthread=" + GetCurrentThreadId() + "\n";
                File.WriteAllText(stem + ".txt", details);
                using (FileStream file = new FileStream(stem + ".dmp", FileMode.Create, FileAccess.Write, FileShare.Read))
                {
                    DumpException info = new DumpException { ThreadId = GetCurrentThreadId(), ExceptionPointers = pointers, ClientPointers = false };
                    bool ok = MiniDumpWriteDump(GetCurrentProcess(), GetCurrentProcessId(), file.SafeFileHandle.DangerousGetHandle(), 0, ref info, IntPtr.Zero, IntPtr.Zero);
                    File.AppendAllText(stem + ".txt", "dump_written=" + ok + "\nwin32_error=" + (ok ? 0 : Marshal.GetLastWin32Error()) + "\n");
                }
            }
            catch { /* Diagnostic failures must not intercept or change the native fault. */ }
            return 0; // EXCEPTION_CONTINUE_SEARCH
        }
    }
}
