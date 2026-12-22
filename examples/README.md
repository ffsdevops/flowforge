# Order approval

Import [order-approval.json](order-approval.json) in Builder. This example routes orders automatically using a boolean in the run input. It has no external dependencies.

| Run input | Completed step | Skipped step |
| --- | --- | --- |
| `{"approved": true}` | accept | reject |
| `{"approved": false}` | reject | accept |
| `{}` | reject | accept |

Use **Save & run** and open the event log. Select **skipped** to see which branch did not run. For a decision made by a person during execution, start with the **Human approval** template instead.
