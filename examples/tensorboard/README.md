# TensorBoard

Set `EVENT_DIR` to a dedicated event directory on this Mac. From this example directory, run

```sh
: "${EVENT_DIR:?Set EVENT_DIR first}"
docker build -t minibox-tensorboard:local .
minibox --local deploy --data "$EVENT_DIR" --dry-run --json
```

Check the directory and local access. If the preview looks right, run

```sh
minibox --local deploy --data "$EVENT_DIR"
```

Open the local URL printed by `deploy` and check that your runs appear.
TensorBoard reads the directory at `/data` through a read-only mount.

Keep training and any sync credentials on the host. Mount only the events
you want viewers to see. They can include text samples and run names.
