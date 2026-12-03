# appimage-lib-check

Check whether the shared library selected from an AppImage bundle provides the versioned interfaces that a Linux library or executable requires. The CLI reads three ELF files with GNU `readelf`.

## Requirements

- Linux
- Python 3.9 or newer
- GNU `readelf` on `PATH` (usually supplied by `binutils`)
- An already extracted bundle and the relevant host ELF files

## Try the release

Download the `v0.1.0` executable and checksum file from [GitHub Releases](https://github.com/erossx/appimage-lib-check/releases). Run the executable from a temporary directory with Python and GNU `readelf` available.

```sh
workdir=$(mktemp -d)
cd "$workdir" || exit 2
release=https://github.com/erossx/appimage-lib-check/releases/download/v0.1.0
curl --fail --location --output appimage-lib-check "$release/appimage-lib-check" || exit 2
curl --fail --location --output SHA256SUMS "$release/SHA256SUMS" || exit 2
sha256sum --check SHA256SUMS && chmod +x appimage-lib-check || exit 2
./appimage-lib-check --help
```

Use a new temporary directory for a later release and follow the same checksum verification.

## Check a library

```sh
./appimage-lib-check \
  --consumer /path/to/consumer.so \
  --host-library /path/to/host/libexample.so.1 \
  --bundle-library /path/to/AppDir/usr/lib/libexample.so.1
```

Replace all three paths with real ELF files. The consumer is the executable or shared object that directly needs the library. It can be a host library loaded by the application. The host and bundled libraries must have the same SONAME and be compatible with the consumer's ELF format and architecture.

**Supply the bundled library that the loader would use in place of the host library.** You can establish that ordering from the launcher, its library paths, or a loader trace.

Add `--json` for machine-readable output:

```sh
./appimage-lib-check \
  --consumer /path/to/consumer.so \
  --host-library /path/to/host/libexample.so.1 \
  --bundle-library /path/to/AppDir/usr/lib/libexample.so.1 \
  --json
```

### Exit status

| Code | Meaning |
| --- | --- |
| `0` | The bundle satisfies the inspected requirements, within this check's scope. |
| `1` | The bundle lacks a required version node or versioned dynamic symbol that the host provides. |
| `2` | Invalid or unverifiable input: for example, mismatched ELF files/SONAMEs, no applicable versioned dependency, or a host library that does not satisfy the required ABI. |

The CLI writes details for exit `2` to standard error.

## What v0.1.0 checks

For the selected dependency, the CLI compares the consumer's strongly required GNU ELF version nodes and versioned dynamic symbols against both library files. It checks symbol availability as well as version names: having the right version node alone is insufficient.

A result covers GNU ELF version requirements for one explicit dependency. Unversioned symbols, transitive dependencies, and actual application startup require separate checks.

`appdir-lint` checks bundle contents against an exclusion list. This tool complements that approach by comparing an explicitly chosen consumer and two concrete ELF libraries.

## Motivation and evidence

A SteamOS user found that the bundled libsystemd was missing versions required by the host libmount. [SteamOS issue #3041 logs](https://github.com/ValveSoftware/SteamOS/issues/3041#issuecomment-6639936544)

A Cockpit Tools AppImage failure illustrates the analogous problem with an unversioned Wayland symbol. This version checks only versioned requirements. [Cockpit Tools issue #3187](https://github.com/jlcodes99/cockpit-tools/issues/3187)

## Development

Run the Linux test suite from the repository root:

```sh
python3 -m unittest discover -s tests -v
```

The Linux tests compile purpose-built shared objects and cross-check the results with the native dynamic loader.

## License

MIT. See [LICENSE](LICENSE).
