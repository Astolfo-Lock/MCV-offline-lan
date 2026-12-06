using Mono.Cecil;
using Mono.Cecil.Cil;

static class LocalMatchmakingPatch
{
    static readonly string[] Entries = { "StartAutoMatch", "StartAutoMatchSameAsPlayerLevel", "NativeStartMatchWithBots", "NativeOnStartGroupPlay" };
    public static void Apply(ModuleDefinition game, ModuleDefinition bridge)
    {
        var helper = bridge.GetType("EngineBridge.Class1").Methods.Single(m => m.Name == "TryStartHostedMatch");
        if (helper.ReturnType.FullName != "System.Boolean" || helper.Parameters.Count != 1
            || helper.Parameters[0].ParameterType.FullName != "Game.GameClientComponent")
            throw new InvalidOperationException("Unexpected local matchmaking ABI");
        var reference = game.ImportReference(helper);
        foreach (var name in Entries)
        {
            var method = game.GetType("Game.GameClientComponent").Methods.Single(m => m.Name == name && m.Parameters.Count == 0);
            if (!method.HasBody || method.ReturnType.FullName != "System.Void") throw new InvalidOperationException("Unexpected matchmaking entry point");
            var il = method.Body.GetILProcessor();
            var original = method.Body.Instructions[0];
            il.InsertBefore(original, il.Create(OpCodes.Ldarg_0));
            il.InsertBefore(original, il.Create(OpCodes.Call, reference));
            il.InsertBefore(original, il.Create(OpCodes.Brfalse, original));
            il.InsertBefore(original, il.Create(OpCodes.Ret));
        }
    }
    public static void Verify(ModuleDefinition game)
    {
        foreach (var name in Entries)
        {
            var method = game.GetType("Game.GameClientComponent").Methods.Single(m => m.Name == name && m.Parameters.Count == 0);
            var instructions = method.Body.Instructions;
            if (instructions[0].OpCode != OpCodes.Ldarg_0 || instructions[1].OpCode != OpCodes.Call
                || instructions[1].Operand is not MethodReference helper || helper.Name != "TryStartHostedMatch"
                || helper.DeclaringType.FullName != "EngineBridge.Class1" || helper.ReturnType.FullName != "System.Boolean"
                || instructions[2].OpCode != OpCodes.Brfalse || instructions[2].Operand != instructions[4]
                || instructions[3].OpCode != OpCodes.Ret)
                throw new InvalidOperationException("Local matchmaking patch verification failed: " + name);
        }
    }
}
