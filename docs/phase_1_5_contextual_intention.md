# FRIDAY Phase 1.5 contextual intention understanding

Tracking issue [#165](https://github.com/thisisanimesh01/friday/issues/165),
epic [#149](https://github.com/thisisanimesh01/friday/issues/149), and
[milestone 2](https://github.com/thisisanimesh01/friday/milestone/2).
The recovered branch started at `c694b1692e78a1f40a672d9207caeca441f74caf`.
Release status stays open through review and exact-head CI.

## Architecture and state

Text and voice both call `CognitiveCore.process_turn`. Raw privacy and intent-shape checks run before context can affect routing. The contextual interpreter selects at most the immediately preceding exchange. A topic change suppresses it. Related wording, pronouns, follow-ups and corrections can carry this exchange into the conversational model request. Sensitive text is excluded from the context envelope and session history. Earlier dialogue remains quoted data in the prompt.

The app consumes a single model request as a stream. Context-bearing inference uses the local provider and returns a limitation if it is unavailable. Existing automatic provider behavior remains available for ordinary context-free model requests. Deterministic math and clarification skip inference. A referenced action target must be supplied in the current request. A concrete indirect app launch uses the existing macOS route and its authorization rules. Compound calculations are pure. Compound action requests ask for separate turns so each action can pass authorization.

## Bug tracker and acceptance matrix

| ID | Severity | Reproduction | Correction and acceptance |
| --- | --- | --- | --- |
| P15-01 | High | Submit an ordinary conversational turn after Phase 1.4 selection. An eager stream ran in `CognitiveCore.process_turn` before the app consumed its model outcome. | Only the terminal stream invokes the provider. Count loopback transport calls in multi-turn sessions and check deterministic turns make zero. |
| P15-02 | High | Follow a question about Python with a question about monsoon rainfall. The previous exchange was included unconditionally. | `select_context` gates the immediately previous exchange. Check a topic switch, relevant wording, pronouns and continuation after the switch. |
| P15-03 | High | Submit a compound containing an action and an unrelated clause, or an action with a pronoun target. The legacy compound helper could dispatch a clause independently. | `CognitiveCore.process_turn` asks for clarification before dispatch. Exercise negated, quoted, hypothetical, indirect and compound cases with a dispatch spy. |
| P15-04 | Medium | Ask “Tell me more” or “Can you compare them?” after a relevant exchange. Broad ambiguity matching could stop before the model request. | Allow bounded language-only continuations to reach the model with the eligible exchange. Missing context still requires clarification on ambiguous input. |
| P15-05 | High | Submit “close Safari.” The NLU could canonicalize a close verb to an app launch. | Match launch verbs only in the launch branch and preserve input for macOS close routing. Check the original command reaches the route once. |

## Verification and handoff

The synthetic terminal matrix crosses the real session loop, CognitiveCore, prompt serialization and inference stream. It records model requests at the Ollama transport. Separate negative cases intercept action routing. A real loopback dry run checks the installed `qwen2.5:3b` with synthetic prompts and persistence disabled. Physical voice behavior and the full range of natural-language ambiguity require further verification.

The regression suite runs in a tracked-source snapshot with synthetic user paths. The protected data, approved voice assets and stable installation are outside the audit. Publication scope is the explicitly reviewed Phase 1.5 diff.

## Performance and scope

Provider invocations are counted per turn. Comprehensive latency benchmarks, performance tuning and broader noncritical NLU coverage are deferred to Phase 1.6. Media integration remains assigned to Phase 8.
