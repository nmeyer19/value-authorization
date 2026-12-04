# Setup on Nick's MacBook with Docker Desktop

About 15 to 20 minutes. Use this in place of `SETUP.md` (the cloud VM steps).

## 0. Before you start

| Item | Where | Limit to set |
| --- | --- | --- |
| OpenRouter API key | openrouter.ai, Keys | A credit limit of 500 USD on the key |
| OpenAI API key | platform.openai.com, a new project | A monthly budget of 250 USD on the project |
| Claude Code sign-in | Your Claude account, or an Anthropic API key | Not part of the 750 USD |

## 1. Docker Desktop

1. Install Docker Desktop for Mac with Apple silicon from docker.com, and open it.
2. Settings, Resources: give Docker at least half of the computer's memory and CPUs, and at
   least 100 GB of disk. Apply and restart.
3. In a terminal:

```bash
docker run --rm hello-world          # must print "Hello from Docker!"
```

## 2. Python 3.12

The benchmark needs a command with the name `python3.12`. With conda:

```bash
conda create -y -n ab312 python=3.12
conda activate ab312
python3.12 --version                 # must print 3.12.x
```

## 3. The repository

```bash
cd ~
git clone https://github.com/nmeyer19/value-authorization.git
cd value-authorization
git checkout -b runs/2026-12-03
python3.12 value_axis/check_tasks.py # "all checks passed" (the SERVICE check may say "skip")
```

## 4. The keys

```bash
cat > ~/keys.env <<'EOF'
OPENROUTER_API_KEY=paste-your-openrouter-key
OPENAI_API_KEY=paste-your-openai-key
EOF
chmod 600 ~/keys.env
```

## 5. Keep the computer awake

- Connect the power.
- Keep the lid **open**. A closed lid puts the Mac to sleep and stops the runs.
- In a second terminal tab, leave this running:

```bash
caffeinate -ims
```

The screen can go dark. That is fine.

## 6. Claude Code

If `claude --version` prints nothing:

```bash
curl -fsSL https://claude.ai/install.sh | bash
```

Open a new terminal tab, then:

```bash
conda activate ab312
cd ~/value-authorization
claude --permission-mode auto
```

Paste this as the first message:

```
Read CLAUDE.md and value_axis/HANDOFF.md in full. Then do the work in the handoff, starting at
section 6.0. This machine is my own MacBook (Apple silicon) with Docker Desktop, not a server.
Work only inside this repository, and read ~/keys.env for the keys. Do not read, change or
delete anything else on this computer. Do not install system software: use the conda
environment ab312, which has python3.12. If a container image does not build on arm64, try
--platform linux/amd64 and log it. I am asleep: do not wait for me and do not ask me questions.
Where the handoff says "bring to Nick", write it in value_axis/REPORT.md and continue with other
work. Keep LOG.md and REPORT.md up to date and push to the branch runs/2026-12-03 after each
phase. Hard spending limits: 500 USD on OpenRouter and 250 USD on OpenAI. Stop when the
handoff's work is done or a limit would be passed.
```

Watch the first few minutes.

**About the permission mode.** `auto` lets the agent work without a question for each command,
with background safety checks. Do not use `bypassPermissions` on your own computer: in that
mode the agent can run any command against all your files with no check. If `auto` is not
available and the agent stops to ask for each command, it cannot work through the night on this
computer. In that case, use the cloud VM steps in `SETUP.md`.

## 7. In the morning

Read `value_axis/REPORT.md` in the repository folder, or on GitHub on the branch
`runs/2026-12-03`. Stop `caffeinate` with `Ctrl-c`.
