"""Core module — lazy imports to avoid circular dependency with agents."""


def __getattr__(name: str):
    if name == "KolaChief":
        from kola_multi_agent.core.chief import KolaChief
        return KolaChief
    if name == "CommandPlanner":
        from kola_multi_agent.core.planner import CommandPlanner
        return CommandPlanner
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["KolaChief", "CommandPlanner"]
