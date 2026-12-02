# Per-account settings

`16_pilot/pilot.sub` reads `accounts/<user name of whoever submits>/site.sub.inc` and `agent.sub.inc` (HTCondor's `$ENV(USER)`). Everything else is the same code for every account. Git ignores the folders here, because they hold your account's paths.

## Make your folder

The examples use `bbadger` as the user name. Use yours.

1. **`site.sub.inc`**, the paths of the files in your /staging folder. The decision-point experiments have a tool that writes it:
   ```
   mkdir -p accounts/bbadger
   NETID=bbadger OUT=accounts/bbadger/site.sub.inc bash ../../decision-points/tools/make_site_inc.sh
   ```
2. **`agent.sub.inc`**, where the agent container is. The container is under 1 GB, and CHTC's file guide puts such files in /home, so it is sent with a plain path:
   ```
   # Included by the live SWE-agent submit files. Must match AGENT_SIF_NAME in common/agent.env.
   AGENT_SIF_NAME = sweagent-ct-bf15b5f-rex130-v1.sif
   AGENT_SIF_URL = /home/bbadger/freshlog/sif/sweagent-ct-bf15b5f-rex130-v1.sif
   ```

3. **Copy both files to `pipeline/`.** The jobs of steps 12, 14 and 15 read them from there:
   ```
   cp accounts/bbadger/site.sub.inc accounts/bbadger/agent.sub.inc .
   ```

## Check before the first job

`condor_submit pilot.sub -dry-run - | grep -iE 'staging|sif'` from `16_pilot/` should show only your own paths.

The agent container used for A7 had sha256 `6cc37c91316e3da5622bbb40b2d921146926cb5aa2d22370a09443d9e1b52f04`. A rebuild from `12_agent_build/` gives a different file, because the build is not byte-for-byte reproducible.
