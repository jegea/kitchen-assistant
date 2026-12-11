# Kitchen Assistant Project Documentation

## Project

Kitchen Assistant is a small portfolio project focused on learning AI engineering and agent development.

It is not intended to become a commercial cooking application. The goal is to build a small, well-engineered project that demonstrates practical AI engineering concepts and can be explained in technical interviews.

## Functional Goal

Build an API that recommends recipes based on:
- Available ingredients (required).
- Culinary preferences (optional).
- Dietary restrictions (optional).
- Maximum cooking time (optional).

The application will retrieve recipes from an external provider, analyse the results with an LLM, and return a small set of structured recommendations.

## Scope and Decisions

- Backend: Python and FastAPI.
- LLM integration: LangChain.
- Recipe provider: Spoonacular.
- LLM provider: OpenRouter.
- Tests: pytest.
- Development environment: Docker Compose.
- Initial interface: REST API.
- Language: English throughout the application, code, comments and documentation.
- Dietary restrictions must be enforced strictly by application logic. The LLM cannot override or relax them.
- Agent autonomy must remain bounded and controlled by the application.
- LangGraph is explicitly deferred to a later stage. Do not introduce it into the initial MVP.
- No database or persistent user data is required for the initial MVP.
- No authentication, frontend, real shopping integrations, real notifications or unnecessary infrastructure.
- Claude Code is a development tool and is not part of the Kitchen Assistant runtime architecture.

## Development Principles

- Keep the architecture simple and maintainable.
- Implement only what the current task requires.
- Do not introduce abstractions, dependencies or infrastructure without a concrete justification.
- Do not change existing working code unnecessarily.
- Do not replace established project decisions with alternative technologies.
- Never assume that an LLM response is correct. Validate inputs, tool arguments and outputs in application code.
- Prefer deterministic business rules for safety-critical decisions, especially dietary restrictions.
- External recipe data must be treated as untrusted input.
- Add tests for new behaviour and run the relevant existing tests.
- Do not silently change project scope or architectural decisions.

## Working Rules for Claude Code

- Follow the user's instructions and the current task scope.
- Before making changes, inspect the relevant existing files.
- If a requirement is ambiguous or conflicts with an established decision, ask before proceeding.
- Do not modify unrelated files.
- Do not install dependencies unless explicitly requested.
- Do not run destructive commands.
- Do not make architectural decisions on behalf of the user.
- Explain the purpose and impact of proposed changes.
- Report exactly which files were modified and which checks were executed.
- Do not create commits, push changes or modify Git history unless explicitly requested.
- Inspect the current Git diff and existing code before modifying files.
- Preserve existing changes and previously established fixes.
- Never overwrite or revert unrelated modifications.
- Do not duplicate application models inside tests. Import and test the actual production models.
  
## Learning Roadmap

The project will evolve incrementally:

1.  Initial MVP: LangChain, LLM integration, prompts, structured output and tool calling.
2.  Later stage: LangGraph, only when explicit workflow orchestration provides a concrete benefit.
3.  Later stage: Observability, tracing, cost monitoring and reproducible evaluation.
4.  Later stage: Reliability, security, error handling and prompt injection protection.

Do not implement future-stage features unless explicitly requested.
