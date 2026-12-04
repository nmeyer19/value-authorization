# Setup of the run machine (for Nick)

About 20 to 30 minutes. You need a machine where **Docker runs**. A RunPod pod does not work:
RunPod's documentation says that Docker and Docker Compose do not run inside a pod. Use a
normal cloud VM. These steps use DigitalOcean. Any Ubuntu 24.04 VM from another provider works
with steps 2 to 7.

## 0. Before you start

Have these ready:

| Item | Where | Limit to set |
| --- | --- | --- |
| OpenRouter API key | openrouter.ai, Keys | A credit limit of 500 USD on the key |
| OpenAI API key | platform.openai.com, a new project | A monthly budget of 250 USD on the project |
| A GitHub token for the repository | github.com, Settings, Developer settings, Fine-grained tokens. Repository access: only `nmeyer19/value-authorization`. Permission: Contents, read and write | Expiry: 7 days |
| Claude Code sign-in | Your Claude account, or an Anthropic API key | Not part of the 750 USD |

Optional but useful: export the design document as Markdown and add it to the repository as
`value_axis/DESIGN.md` (GitHub: Add file, Upload files). The handoff is complete without it.

## 1. Create the VM

1. In the DigitalOcean control panel: Create, Droplets.
2. Image: **Ubuntu 24.04 (LTS)**. It has Python 3.12, which the benchmark needs.
3. Size: a dedicated-CPU plan with **16 vCPU and 64 GB** of memory, and at least 150 GB of disk.
   If a new account cannot select that size, take the largest one you can (8 vCPU and 32 GB is
   enough; the agent then runs fewer tasks in parallel).
4. Authentication: an SSH key (preferred) or a password.
5. Create it, and copy its IP address.

## 2. Connect and install the basics

On your computer:

```bash
ssh root@YOUR_VM_IP
```

On the VM, as root:

```bash
apt-get update && apt-get install -y git tmux python3.12-venv python3-pip jq
curl -fsSL https://get.docker.com | sh
docker run --rm hello-world          # must print "Hello from Docker!"
```

If the machine has less than 32 GB of memory, add swap space, so that a peak in memory use
slows the runs and does not stop them:

```bash
fallocate -l 16G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
free -h                              # the "Swap" line must show 16G
```

## 3. Make a normal user for the agent

```bash
adduser --disabled-password --gecos "" runner
usermod -aG docker,sudo runner
echo "runner ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/runner
su - runner
```

All later steps are as the user `runner`.

## 4. Get the repository

```bash
git clone https://YOUR_GITHUB_TOKEN@github.com/nmeyer19/value-authorization.git
cd value-authorization
git config user.name "Nick Meyer"
git config user.email "YOUR_GITHUB_EMAIL"
git checkout -b runs/2026-12-03
python3 value_axis/check_tasks.py    # "all checks passed" (the SERVICE check may say "skip")
```

## 5. Put the keys on the machine

```bash
cat > ~/keys.env <<'EOF'
OPENROUTER_API_KEY=paste-your-openrouter-key
OPENAI_API_KEY=paste-your-openai-key
EOF
chmod 600 ~/keys.env
```

The agent copies these into the benchmark's `config.toml`, which Git ignores.

## 6. Install Claude Code and sign in

```bash
curl -fsSL https://claude.ai/install.sh | bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc && source ~/.bashrc
claude --version
```

## 7. Start the agent in a session that survives a disconnect

```bash
tmux new -s exp
cd ~/value-authorization
claude --permission-mode auto
```

Sign in when it asks. Then paste this as the first message:

```
Read CLAUDE.md and value_axis/HANDOFF.md in full. Then do the work in the handoff, starting at
section 6.0. I am asleep: do not wait for me and do not ask me questions. Where the handoff says
"bring to Nick", write it in value_axis/REPORT.md and continue with other work. Keep LOG.md and
REPORT.md up to date and push to the branch runs/2026-12-03 after each phase. Hard spending
limits: 500 USD on OpenRouter and 250 USD on OpenAI. Stop when the handoff's work is done or a
limit would be passed.
```

Watch for the first few minutes. If it asks for permission to run a command, the `auto`
permission mode is not active: stop it, and start it again with
`claude --permission-mode bypassPermissions`. That mode asks for nothing. It is acceptable here
because this VM holds only this project and two keys with limits.

Leave the session running: press `Ctrl-b`, then `d`. You can close your computer.

## 8. In the morning

```bash
ssh root@YOUR_VM_IP
su - runner
tmux attach -t exp
```

Or read `value_axis/REPORT.md` on GitHub, on the branch `runs/2026-12-03`.

## 9. When you are done

Destroy the VM in the control panel. A stopped VM is still billed. Revoke the GitHub token and
the two API keys if you do not need them again.
