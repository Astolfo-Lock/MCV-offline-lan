using Mono.Cecil;
using Mono.Cecil.Cil;

public static class LobbySecurityPatch
{
    public static void Apply(ModuleDefinition engine, ModuleDefinition bridge)
    {
        var helpers = bridge.GetType("EngineBridge.LobbyAuthorization")
            ?? throw new InvalidOperationException("Bridge lacks lobby authorization helpers.");
        var baseServer = engine.GetType("Gameloft.Engine.LocalAnubis.BaseServer");
        var login = baseServer.Methods.Single(m => m.Name == "Login");
        ReplaceWithHelper(engine, login, helpers.Methods.Single(m => m.Name == "SecureLogin"));

        var state = baseServer.NestedTypes.Single(t => t.Name.StartsWith("<ProcessMessage>"));
        var moveNext = state.Methods.Single(m => m.Name == "MoveNext");
        var dispatch = moveNext.Body.Instructions.Where(i => i.Operand is MethodReference r
            && r.Name == "ProcessRequest" && r.DeclaringType.FullName == baseServer.FullName).ToArray();
        if (dispatch.Length != 1) throw new InvalidOperationException("Expected one Anubis message dispatch callsite.");
        dispatch[0].OpCode = OpCodes.Call;
        dispatch[0].Operand = engine.ImportReference(helpers.Methods.Single(m => m.Name == "DispatchRequest"));

        var finder = engine.GetType("Gameloft.Engine.LocalAnubis.FinderHTTPMessageHandler");
        ReplaceWithHelper(engine, finder.Methods.Single(m => m.Name == "ParseUser"),
                          helpers.Methods.Single(m => m.Name == "SecureFinderUser"));
        Verify(engine);
    }

    private static void ReplaceWithHelper(ModuleDefinition engine, MethodDefinition method, MethodDefinition helper)
    {
        if (helper.Parameters.Count != method.Parameters.Count + 1
            || helper.ReturnType.FullName != method.ReturnType.FullName)
            throw new InvalidOperationException("Lobby helper ABI mismatch: " + method.FullName);
        method.Body = new MethodBody(method) { MaxStackSize = helper.Parameters.Count };
        var il = method.Body.GetILProcessor();
        il.Emit(OpCodes.Ldarg_0);
        foreach (var parameter in method.Parameters) il.Emit(OpCodes.Ldarg, parameter);
        il.Emit(OpCodes.Call, engine.ImportReference(helper));
        il.Emit(OpCodes.Ret);
    }

    public static void Verify(ModuleDefinition engine)
    {
        var server = engine.GetType("Gameloft.Engine.LocalAnubis.BaseServer");
        var login = server.Methods.Single(m => m.Name == "Login");
        var state = server.NestedTypes.Single(t => t.Name.StartsWith("<ProcessMessage>"));
        var moveNext = state.Methods.Single(m => m.Name == "MoveNext");
        var finder = engine.GetType("Gameloft.Engine.LocalAnubis.FinderHTTPMessageHandler").Methods.Single(m => m.Name == "ParseUser");
        foreach (var expected in new[] { (login, "SecureLogin"), (moveNext, "DispatchRequest"), (finder, "SecureFinderUser") })
        {
            int count = expected.Item1.Body.Instructions.Count(i => i.Operand is MethodReference r
                && r.DeclaringType.FullName == "EngineBridge.LobbyAuthorization" && r.Name == expected.Item2);
            if (count != 1) throw new InvalidOperationException("Missing/duplicate lobby security hook " + expected.Item2);
        }
    }
}
