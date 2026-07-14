# Broadcast ramp

After the domain is warmed, the broadcast system takes over to maintain a predictable high-volume newsletter cadence.

## Core idea

Each campaign is scheduled as a paired 2-day send. The operator chooses a ramp week, and the service looks up the two audience IDs assigned to that week.

| Week | Daily target |
|---:|---:|
| Test | 50 |
| 1 | 5,000 |
| 2 | 15,000 |
| 3 | 30,000 |
| 4 | 57,000 |

In production, this pattern was combined with segmentation and ongoing list work to support a larger 75k+ daily contact operation.
