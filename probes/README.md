# Probes

Diagnostic scripts from the reverse-engineering phase. Each one isolated a
single unknown about the Thinkific platform at `course.msmehub.org`. The
knowledge they proved is now baked into `automation/thinkific.py` and
`automation/workflow.py`, so nothing here runs in production - they are
kept as the recipe book and regression reference.

| Probe | What it proved |
|-------|----------------|
| `_probe26.py` | The working registration recipe: wait for `grecaptcha`, clear the `#confirm-email` honeypot, check `user[terms]`, click `button.g-recaptcha`, verify via "MY DASHBOARD". |
| `_probe27.py` | Full end-to-end session through `CourseWorkflow` (async stack): register → enrol → complete lessons → certificate → evidence. |
| `_probe28.py` | Cloudflare Turnstile interstitial behaviour and click strategies on a fresh isolated context. |
| `_probe29.py` | Sign-up form field dump - the input ids literally contain brackets (`user[first_name]`), which is why selectors use `[name='user[...]']`. |

Earlier probes (1-25, removed from the tree but present in git history)
covered: curriculum harvesting, video seek-to-end auto-completion,
`div[role=radio]` survey choices, the enrol/`/order` flow, and the
prerequisite chapter gating.

Run any of them from the repository root:

```
python probes/_probe27.py
```
