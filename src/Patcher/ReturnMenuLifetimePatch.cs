using Mono.Cecil;
using Mono.Cecil.Cil;

public static class ReturnMenuLifetimePatch
{
    public static MethodDefinition Method(ModuleDefinition module) =>
        module.GetType("Game.Medals.AbilityKill").Methods.Single(m => m.Name == "OnPlayerCharacterUnspawned");

    public static void Apply(ModuleDefinition module)
    {
        var method = Method(module);
        var field = method.DeclaringType.Fields.Single(f => f.Name == "enhancementManager");
        if (method.Body.Instructions.Count > 3 && method.Body.Instructions[2].OpCode == OpCodes.Brfalse)
        { Verify(module); return; }
        var instructions = method.Body.Instructions;
        if (instructions[0].OpCode != OpCodes.Ldarg_0 || instructions[1].OpCode != OpCodes.Ldfld
            || instructions[1].Operand is not FieldReference first || first.FullName != field.FullName)
            throw new InvalidOperationException("Unexpected AbilityKill cleanup entry");
        var clear = instructions.Single(i => i.OpCode == OpCodes.Stfld && i.Operand is FieldReference f && f.FullName == field.FullName);
        if (clear.Previous.OpCode != OpCodes.Ldnull || clear.Previous.Previous.OpCode != OpCodes.Ldarg_0)
            throw new InvalidOperationException("Unexpected AbilityKill cleanup assignment");
        var il = method.Body.GetILProcessor();
        var entry = instructions[0];
        il.InsertBefore(entry, il.Create(OpCodes.Ldarg_0));
        il.InsertBefore(entry, il.Create(OpCodes.Ldfld, field));
        // Skip only the missing manager's unsubscribe. Retain the original
        // manager reset and ability unsubscribe, including partial teardown.
        il.InsertBefore(entry, il.Create(OpCodes.Brfalse, clear.Previous.Previous));
        Verify(module);
    }

    public static void Verify(ModuleDefinition module)
    {
        var method = Method(module);
        var body = method.Body.Instructions;
        if (body[0].OpCode != OpCodes.Ldarg_0 || body[1].OpCode != OpCodes.Ldfld
            || body[1].Operand is not FieldReference field || field.Name != "enhancementManager"
            || body[2].OpCode != OpCodes.Brfalse || body[2].Operand is not Instruction target
            || target.OpCode != OpCodes.Ldarg_0 || target.Next.OpCode != OpCodes.Ldnull
            || target.Next.Next.OpCode != OpCodes.Stfld
            || target.Next.Next.Operand is not FieldReference cleared || cleared.FullName != field.FullName)
            throw new InvalidOperationException("Missing precise AbilityKill teardown guard");
    }
}
