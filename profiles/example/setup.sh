# Example profile setup: runs on the runner before the session starts.
# A real profile installs its tools here (or sets IR_IMAGE) and exports settings for the commands.
# Write NAME=value lines to $GITHUB_ENV; every IR_* variable also reaches commands inside a container.
echo "IR_EXAMPLE_PROFILE=example-ok" >> "$GITHUB_ENV"
