from experiments.conference.e4_hardcases.automated_reference import compatibility, definitions


def test_ast_reference_binding_accepts_and_rejects_calls():
    source = "def target(a, b=1, *, mode):\n    return a + b\n"
    assert definitions(source, "target") == [("function", 1)]
    assert compatibility("target(1, mode='x')", "target", source, "target")[0] == "COMPATIBLE"
    assert compatibility("target()", "target", source, "target")[0] == "INCOMPATIBLE"
    assert compatibility("target(*args, mode='x')", "target", source, "target")[0] == "UNSUPPORTED"


def test_ast_reference_does_not_treat_classes_as_function_binding():
    assert compatibility("Thing()", "Thing", "class Thing:\n    pass\n", "Thing")[0] == "UNSUPPORTED"
