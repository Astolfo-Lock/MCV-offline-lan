using Mono.Cecil;
using Mono.Cecil.Cil;

// The local Anubis game configuration expresses timeouts in seconds.
// SIO_KEEPALIVE_VALS consumes milliseconds. Keep this conversion at the
// configuration boundary, leaving SocketExtension's millisecond API intact.
internal static class KeepAliveUnitsPatch
{
    internal static MethodDefinition Target(ModuleDefinition module) => module
        .GetType("Gameloft.Engine.LocalAnubis.BaseServer").NestedTypes.Single(t => t.Name == "ConnectionContext")
        .Methods.Single(m => m.Name == "ConfigureCurrentSocket" && m.Parameters.Count == 0);

    public static void Apply(ModuleDefinition module)
    {
        var method = Target(module);
        var call = method.Body.Instructions.Single(i => i.Operand is MethodReference r
            && r.DeclaringType.FullName == "Gameloft.Engine.SocketExtension" && r.Name == "SetKeepAliveValues");
        var interval = call.Previous;
        var idle = interval.Previous;
        if (interval.OpCode != OpCodes.Ldc_I4_1 || idle.Operand is not MethodReference getter
            || getter.FullName != "System.Int32 Gameloft.Engine.LocalAnubis.GameConfig::get_SocketTimeout()")
            throw new InvalidOperationException("Unexpected Anubis keepalive configuration; refused double conversion");
        interval.OpCode = OpCodes.Ldc_I4;
        interval.Operand = 1000;
        var il = method.Body.GetILProcessor();
        var factor = il.Create(OpCodes.Ldc_I4, 1000);
        il.InsertAfter(idle, factor);
        il.InsertAfter(factor, il.Create(OpCodes.Mul_Ovf));
        Verify(module);
    }

    public static void Verify(ModuleDefinition module)
    {
        var body = Target(module).Body.Instructions;
        var call = body.Single(i => i.Operand is MethodReference r
            && r.DeclaringType.FullName == "Gameloft.Engine.SocketExtension" && r.Name == "SetKeepAliveValues");
        if (call.Previous.OpCode != OpCodes.Ldc_I4 || (int)call.Previous.Operand != 1000
            || call.Previous.Previous.OpCode != OpCodes.Mul_Ovf
            || call.Previous.Previous.Previous.OpCode != OpCodes.Ldc_I4
            || (int)call.Previous.Previous.Previous.Operand != 1000
            || call.Previous.Previous.Previous.Previous.Operand is not MethodReference getter
            || getter.Name != "get_SocketTimeout")
            throw new InvalidOperationException("Keepalive seconds-to-milliseconds conversion missing");
    }
}
