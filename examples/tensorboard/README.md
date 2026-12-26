# TensorBoard

From this directory, build the image and pass the event directory on your Mac.

```sh
docker build -t homedeploy-tensorboard:local .
homedeploy deploy --data /path/to/event-directory
```

Open the local URL printed by `deploy` and check that your runs appear.
TensorBoard reads the directory at `/data` through a read-only mount.

Keep training and any sync credentials on the host. Mount only the events
you want viewers to see. They can include text samples and run names.
