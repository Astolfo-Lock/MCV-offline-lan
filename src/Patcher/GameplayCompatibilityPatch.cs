using Mono.Cecil;
using Mono.Cecil.Cil;

public static class GameplayCompatibilityPatch
{
    public static void Apply(ModuleDefinition game)
    {
        var tesla = game.GetType("Game.TeslaTetherEnhancementComponent");
        var timer = tesla.Fields.Single(f => f.Name == "tetherTimer");
        var update = tesla.Methods.Single(m => m.Name == "OnUpdate");
        var baseCall = update.Body.Instructions.First(i => i.OpCode == OpCodes.Call && i.Operand is MethodReference r && r.Name == "OnUpdate");
        var original = baseCall.Next;
        var il = update.Body.GetILProcessor();
        foreach (var instruction in new[] { il.Create(OpCodes.Ldarg_0), il.Create(OpCodes.Ldfld, timer), il.Create(OpCodes.Brtrue, original), il.Create(OpCodes.Ret) })
        { il.InsertAfter(baseCall, instruction); baseCall = instruction; }
        var projectile = tesla.Fields.Single(f => f.Name == "_projectile");
        var pending = tesla.Fields.Single(f => f.Name == "disableProjectileInPostUpdate");
        var post = tesla.Methods.Single(m => m.Name == "OnPostUpdate");
        var postBase = post.Body.Instructions.First(i => i.OpCode == OpCodes.Call && i.Operand is MethodReference r && r.Name == "OnPostUpdate");
        var postOriginal = postBase.Next;
        var postIl = post.Body.GetILProcessor();
        foreach (var instruction in new[] { postIl.Create(OpCodes.Ldarg_0), postIl.Create(OpCodes.Ldfld, projectile), postIl.Create(OpCodes.Brtrue, postOriginal), postIl.Create(OpCodes.Ldarg_0), postIl.Create(OpCodes.Ldc_I4_0), postIl.Create(OpCodes.Stfld, pending), postIl.Create(OpCodes.Ret) })
        { postIl.InsertAfter(postBase, instruction); postBase = instruction; }
        ReturnMenuLifetimePatch.Apply(game);
        Verify(game);
    }
    public static void Verify(ModuleDefinition game)
    {
        ReturnMenuLifetimePatch.Verify(game);
        var tesla = game.GetType("Game.TeslaTetherEnhancementComponent");
        foreach (var pair in new[] { ("OnUpdate", "tetherTimer"), ("OnPostUpdate", "_projectile") })
        {
            var method = tesla.Methods.Single(m => m.Name == pair.Item1);
            var baseCall = method.Body.Instructions.First(i => i.OpCode == OpCodes.Call && i.Operand is MethodReference r && r.Name == pair.Item1);
            if (baseCall.Next.OpCode != OpCodes.Ldarg_0 || baseCall.Next.Next.Operand is not FieldReference f || f.Name != pair.Item2 || baseCall.Next.Next.Next.OpCode != OpCodes.Brtrue)
                throw new InvalidOperationException("Missing Tesla lifetime guard " + pair.Item1);
        }
    }
}
