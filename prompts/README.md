# Prompt templates

One folder per prompt version (DD-09). The version (folder name) is logged with every attempt
as `prompt_version`, so any result can be traced back to the exact prompt text.

- `understand.md`: docs -> facts JSON (scored against `expected` in `apis/<name>.yaml`).
- `generate.md`: facts + docs -> Airbyte low-code manifest YAML.
- `repair.md`: current manifest + runtime errors/validator output -> fixed manifest.
  It never contains ground truth (DD-08).

Templates use Python `string.Template` placeholders (`$name`). A literal dollar sign is `$$`.
Every template starts with a `STAGE:` line; the replay model checks it in tests.

To change a prompt, copy the folder to `v2/`, edit, and set `PROMPT_VERSION` in
`src/connector_eval/pipeline/prompts.py`.
