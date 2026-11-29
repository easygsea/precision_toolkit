---
name: pr
description: "Use when writing a PR body."
---

Use this template for writing the PR body:

```markdown
## Summary

<diagram, diff-sketch, or tree>

## Evidence

- **Before:** <screenshot/output/failing test run>
  **After:** <screenshot/output/passing test run>

## Merge Danger

**Door:** <one-way or two-way>

<optional: description>

**Blast Radius:** <one-word description>

<optional: potential ramifications of merge>

## Risk Assessment

### Risk 1: <short_description>

#### Description: <long_description>

#### Controls:
* <control_1>
* <control_2>
* ...

#### Scores:
* Severity <severity_score>: <justification>
* Probability <probability_score>: <justification>
* Detectability <detectability_score>: <justification>

### Risk 2: ...
...

### Risk Summary

||Risk #||Severity||Probability||Detectability||Risk Level (Severity * (Probability + Detectability))||Revalidation/reverification required||
|1|<severity>|<probability>|<detectability>|<risk_score> (<risk_level_description>)|<requirement>|
```

## Sections

Skip all preambles and keep prose brief. Use the user's domain language from
`GLOSSARY.md` (if it exists).

### Summary

Pick the smallest view that makes the key point clear.

- Show logic or an algorithm as pseudocode:

```text
on(save)
  if content is unchanged
    return cached result
  write new content
  return fresh result
```

- Show runtime control flow as a call tree:

```text
submitForm
  createSession
    persistPrompt
    launchAgent
  navigateToSession
```

- Show UI structure as a component tree, including state and module boundaries that
  matter:

```text
<SessionPage> (apps/example/src/routes/session.tsx)
  useSessionEvents()
  <SessionToolbar>
    <RunSkillButton> (packages/ui)
```

- Show file responsibility or a broad refactor as a shallow file tree:

```text
src/
├── commands/       # parses user actions
├── sessions/       # owns session state
└── transport/      # sends API requests
```

- Show component interaction, control flow, or data flow with Mermaid:

```mermaid
sequenceDiagram
    participant User
    participant UI
    participant Daemon
    User->>UI: choose command
    UI->>Daemon: send expanded prompt
    Daemon-->>UI: stream result
```

- Use `diff` when the point is what changes and the surrounding shape already exists.
  Match the diff shape to the topic.

For a component change:

```diff
 <SessionPage>
   useSessionEvents()
   <SessionToolbar>
+    <RunSkillButton />
   <SessionTimeline>
+    <SkillResultCard />
```

For a file-layout change:

```diff
 src/
 ├── commands/
+│   └── show-me.ts       # expands the slash command
 ├── sessions/
-└── transport.ts
+└── transport/
+    ├── client.ts
+    └── stream.ts
```

For a call-tree or call-stack change:

```diff
 submitForm
   createSession
     persistPrompt
+    expandSkillMention
     launchAgent
-  navigateToSession
+  navigateToSession
+    subscribeToEvents
```

For a state or control-flow change:

```diff
 on(save)
-  write content
+  if content is unchanged
+    return cached result
+  write new content
+  invalidate cache
```

- Show the whole block when most of it is new, when omitted context would hide ownership
  or order, or when the user needs a copyable target shape:

```ts
function expandSkill(command: string): string {
  const skillName = command.slice(1);
  return `use the ${skillName} skill`;
}
```

#### Guidance

Place each visual next to the short text it supports. Keep only the calls, files, props,
states, and boundaries needed to answer the user's current question or the options to
resolve the current discussion point.

You may use one of these, you may use several, it is unlikely you will use all of them.
Use your judgement and don't overwhelm the user.

### Evidence

Concrete evidence that the change works. Show a before and after.

Screenshots are S-tier - when the environment is set up for it and the change is visual.

Execution-based evidence is A-tier. Test results, console output. Show the exact test
that now fails and passes, using pseudocode.

### Merge Danger

Describe whether it's a one-way or two-way door. You can walk back through two-way
doors, but not one-way doors. A PR that is cheap to roll back is lower risk. Changes
that involve destructive actions or hard-to-reverse decisions are one-way doors.

The blast radius is the potential impact or scope of the changes introduced by this PR.
Consider all possibilities. Examples are layout shift, breakages for consumers, mobile
responsiveness, etc.

### Risk Assessment

Identify every material risk introduced by the change. For each risk, describe the
failure mode, list existing or proposed controls, and justify the severity,
probability, and detectability scores.

Calculate each risk level as `Severity * (Probability + Detectability)` and
include a plain-language risk level description in the summary. State whether
revalidation or reverification is required, including the scope when it is.
