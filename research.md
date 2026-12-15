# QNX Global Hackathon (`qnx.devpost.com`) — Research & Winning Strategy

## 1. Event Overview
- **URL:** https://qnx.devpost.com/
- **Target Platform:** QNX Software Development Platform (SDP) 8.0 (free non-commercial via *QNX Everywhere*; runs on QEMU or Raspberry Pi 5; physical hardware not mandatory).
- **Timeline:** Submissions close December 15, 2026; judging Jan 15–29, 2027; winners Feb 4, 2027.
- **Required Deliverables:**
  1. Public open-source repository (GitHub/GitLab/Bitbucket) with OS license.
  2. Clear build & run instructions.
  3. Public YouTube demo video (< 3 minutes).
  4. Primary category selection.

## 2. Tracks & Prize Pool ($50,000+ USD)
- **Grand Prize (1):** $10,000 USD + *Code the Future* podcast + coffee chat with QNX CEO John Wall.
- **Category Winners (5, 1 per track):** $4,000 USD + exec coffee chat.
  - *Robotics & Medical*
  - *Automotive & Mobility*
  - *Low-level Software*
  - *Developer Tooling & Host Tools*
  - *Open-Source Contribution & Ports*
- **Category Runners-Up (5):** $2,000 USD each.
- **Honorable Mentions (3):** $1,000 USD each.
- **Bonus Prizes ($3,500 USD each):**
  - *Best Codelab / Tutorial* (teaching tasks on/for QNX 8.0)
  - *Best Use of QNX-Specific Technologies* (microkernel, IPC, APS, HAM, Resource Managers, tracelogger)

## 3. Judging Criteria
1. **Technological Implementation & Use of QNX 8.0**
2. **Design & Completeness** (working prototype, polish)
3. **Potential Impact** (real-world automotive/medical/robotics/dev utility)
4. **Innovation & Creativity**

## 4. Known Existing Submissions (Avoid Redundancy)
- `setup-qnx` — GitHub Actions CI for running tests on QNX 8.0 in QEMU.
- `QNX MCP Copilot` — AI context/guardrails for QNX Neutrino 8.0 observability.
- `rtprobe` — Real-time latency profiler & CI gate for timer/IPC budgets.
- `qnx-bld` — Host-side `mkifs` buildfile linter & C API scanner.
- `QNX Port Doctor` / `qnxport` / `QNX Build Doctor` — Porting analysis & build troubleshooting.
- `can-gsusb` — CAN driver port.
- `antiTOUT for QNX` — Safety-critical medical compounding robot app.

## 5. Local Environment Check
- Available on host: `python` (3.12), `node`, `npm`, `gcc` (MinGW64), `git`, `docker`, `wsl`.
- QNX SDP 8.0 (`qnx800`) not found at default Windows paths (`%USERPROFILE%\qnx800`, `C:\qnx800`).

## 6. Sources
- Devpost QNX Global Hackathon (`qnx.devpost.com`) search summaries (December 2026)
- QNX Everywhere & QNX SDP 8.0 hackathon coverage (`qnx.software`, `leadersoftoday.com`, `hiretoday.in`, `devpost.com`)
