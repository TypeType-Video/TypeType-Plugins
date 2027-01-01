<div align="center">
  <img src="https://raw.githubusercontent.com/TypeType-Video/TypeType/main/assets/banner.svg" alt="TypeType" width="100%">
  <h1>TypeType Plugins</h1>
  <p>The list of plugins a TypeType server can install.</p>
</div>

You want to know the current position of TypeType about AI ? Go check [this](https://github.com/TypeType-Video/TypeType/blob/dev/AI_TRANSPARENCY.md).

The plugin index of [TypeType](https://github.com/TypeType-Video). A TypeType server reads it to show its admin a
catalog of plugins to install.

- **Official** plugins are written and maintained by me. A server lists them by default.
- **Community** plugins are written by other people. I only list them; I do not write or maintain them, and they
  are not official TypeType plugins. A server lists them only after its admin enables the community index and
  accepts the warning.

This repository holds links and checks, never plugin code. Each entry is one TOML file that points at a public
repository; `index/official.json` and `index/community.json` are generated from these files and pin the exact
file, hash and commit of every listed release.

## How a plugin is checked

Before a release is listed, the index CI checks that:

- the repository is public and under a free license;
- the release has exactly one `.wasm` file;
- a GitHub build attestation ties that file to the tagged commit of that repository;
- the TypeType engine accepts its manifest, with the same id and version as the entry;
- the manifest tests pass.

A server then checks the sha256 again before it runs anything, asks its admin to approve every host the plugin
wants to reach, and runs it in a sandbox. See the TypeType documentation for the full security model.

## Plugins

<!-- plugins:start -->
### Official services

| Name | Description | Latest | Source |
| --- | --- | --- | --- |
| PeerTube | Videos, channels and comments from the PeerTube instances you choose, including what they federate. | 1.0.0 | [TypeType-Video/TypeType-Plugin-PeerTube](https://github.com/TypeType-Video/TypeType-Plugin-PeerTube) |

### Official integrations

| Name | Description | Latest | Source |
| --- | --- | --- | --- |
| Kodi | Watch your TypeType server from Kodi: sign in with a code, subscriptions, search, history and playback. | - | [TypeType-Video/TypeType-Kodi](https://github.com/TypeType-Video/TypeType-Kodi) |

### Community services

| Name | Description | Latest | Source |
| --- | --- | --- | --- |
| Kick | Kick livestreams, VODs, clips, and channels. | 0.3.0 | [tellur1an/typetype-plugin-kick](https://github.com/tellur1an/typetype-plugin-kick) |
| Rumble | Rumble videos, livestreams, channels, and search. | 0.3.0 | [tellur1an/typetype-plugin-rumble](https://github.com/tellur1an/typetype-plugin-rumble) |
| Bleep | Silences swear words in the videos you play. Needs TypeType 1.25.1 and a Whisper server on your network. | 0.2.0 | [Priveetee/TypeType-Plugin-Bleep](https://github.com/Priveetee/TypeType-Plugin-Bleep) |
<!-- plugins:end -->

## Add your plugin

Start from [TypeType-Plugin-Template](https://github.com/TypeType-Video/TypeType-Plugin-Template), then open a pull
request that adds one file to `community/`. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

The index and its tools are under [MIT-0](LICENSE): use them for anything, no attribution needed. Each listed plugin
keeps its own license, shown in its entry.
