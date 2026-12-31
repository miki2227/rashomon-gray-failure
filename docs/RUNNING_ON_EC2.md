# Running the experiments on EC2

All simulation, benchmark and cluster runs for this project executed on EC2, not on a workstation.
Any Linux machine with Python 3.12 works for the simulator; the cluster testbed needs about 32 vCPU.

| Purpose | Instance used | Duration |
|---|---|---|
| Simulator benchmark | c7i.2xlarge (8 vCPU), Ubuntu 24.04, 40 GiB gp3 | ~8 min per 2,470 scenarios |
| kind + Istio + Online Boutique testbed | c7i.8xlarge (32 vCPU, 64 GiB), Ubuntu 24.04, 100 GiB gp3 | ~10 min setup, ~47 s per window (3–4.5 h per run) |

## Launch

Use a dedicated key pair, a security group that allows SSH from your address only, and a guard so a
forgotten instance cannot run for days:

```bash
cat > userdata.sh <<'UD'
#!/bin/bash
shutdown -h +1440                 # cost guard: self-terminate after 24 h
apt-get update -y && apt-get install -y python3-venv python3-pip docker.io
usermod -aG docker ubuntu
mkdir -p /data && chown ubuntu:ubuntu /data
sudo -u ubuntu python3 -m venv /home/ubuntu/venv
sudo -u ubuntu /home/ubuntu/venv/bin/pip install -q numpy scipy scikit-learn matplotlib pytest
touch /home/ubuntu/READY
UD
aws ec2 run-instances --image-id <ubuntu-24.04-ami> --instance-type c7i.8xlarge \
  --key-name <key> --security-group-ids <sg> --user-data file://userdata.sh \
  --instance-initiated-shutdown-behavior terminate \
  --block-device-mappings 'DeviceName=/dev/sda1,Ebs={VolumeSize=100,VolumeType=gp3,DeleteOnTermination=true}'
```

## Run

```bash
tar czf - rashomon experiments tests testbed | ssh ubuntu@$IP 'mkdir -p pops && tar xzf - -C pops'
ssh ubuntu@$IP 'cd pops && ~/venv/bin/python -m pytest -q tests'
ssh ubuntu@$IP 'cd pops && OMP_NUM_THREADS=1 nohup ~/venv/bin/python experiments/run_eval.py ... > run.log 2>&1 &'
ssh ubuntu@$IP 'cd pops && tar czf - --exclude="*.jsonl" results' | tar xzf -
```

The exact experiment commands are in [SOLUTION.md §9](SOLUTION.md#9-reproducing) and in each script's
docstring.

## A cluster run without a connection

[`testbed/unattended.sh`](../testbed/unattended.sh) takes a machine from empty to the final report by itself. The
user-data below starts it as a system service at boot, so no SSH session has to stay open, or exist at all:

```bash
#!/bin/bash
shutdown -h +420                                            # guard: power off after 7 h whatever happens
echo '@reboot root sleep 5; shutdown -h +90' > /etc/cron.d/guard   # and 90 min after any later boot
systemctl disable --now unattended-upgrades apt-daily.timer apt-daily-upgrade.timer
apt-get update -y && apt-get install -y -o DPkg::Lock::Timeout=300 python3-venv python3-pip docker.io git
usermod -aG docker ubuntu; mkdir -p /data && chown ubuntu:ubuntu /data
sudo -u ubuntu git clone -q https://github.com/miki2227/rashomon-gray-failure /home/ubuntu/repo
sudo -u ubuntu git -C /home/ubuntu/repo checkout -q run3-frozen
sudo -u ubuntu python3 -m venv /home/ubuntu/venv
sudo -u ubuntu /home/ubuntu/venv/bin/pip install -q numpy scipy scikit-learn matplotlib pytest
systemd-run --unit=run3 --uid=ubuntu --setenv=HOME=/home/ubuntu --setenv=USER=ubuntu \
  bash /home/ubuntu/repo/testbed/unattended.sh run3 run2-frozen --calib 20 --healthy 30 --healthy-test 50 \
  --per-family 18 --train-per-family 1 --seed 13
```

Launch with `--instance-initiated-shutdown-behavior stop`. When the run ends the machine powers off, which stops the
hourly charge and keeps the disk. Progress and the report can be read without logging in, also after it stopped:

```bash
aws ec2 get-console-output --latest --output text --instance-id <id> | grep -A60 '\[run3\]'
```

(On Windows, set `PYTHONUTF8=1` first, or the CLI fails on non-Latin characters.)

The third run took 5 hours from launch to power off: 7 min of setup, 9 min of rehearsal, 4 h 38 min of
collection and 5 min of analysis. To fetch the raw windows, change the stopped machine to a small type (`aws ec2 modify-instance-attribute
--instance-type t3.medium`), start it, copy `/data/run3`, and terminate it.

## Lessons from these runs

- **A guard should stop the machine, not terminate it.** A stopped machine costs only its disk, and nothing is lost.

- **Copy results off the machine while the run is going.** The shutdown guard terminated two instances
  before their results had been fetched. The simulator runs were repeated from their seeds with
  identical numbers; the first full cluster run had to be collected again.
- **Do not analyze on the cores you are measuring.** The kind workers are pinned to their own physical
  cores (`testbed/setup.sh`), because a second workload on them looks like the host-CPU fault.
- **Set `OMP_NUM_THREADS=1`** for the multiprocess benchmark; nested BLAS threads slow it down.
