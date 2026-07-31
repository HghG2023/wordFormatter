# ADR 0003: Dispatch operations through a registry

Status: accepted.

Operation type, handler, capability, and implementation are registered centrally. Validation fails before mutation when a handler or capability is absent. The old conditional executor is retained only behind a compatibility adapter for legacy RenderTrees.
