# Codex 0.178.0 Termux source import

This is the Codex tree used for the Android ARM64 Termux build with the local-history change already applied. It is a source snapshot, not a prebuilt installer, a complete offline build cache, or a change to the parent repository's build instructions.

- OpenAI Codex upstream tag: [rust-v0.178.0](https://github.com/openai/codex/tree/rust-v0.178.0). Source archive SHA-256: `44a68c4466567396139c47c29b8e7f254f19eaf442e989246f3d06396720410a`.
- Vendored cc: [1.2.55](https://crates.io/crates/cc/1.2.55), original Cargo checksummed package.
- Vendored Rusty V8: [90a65f88](https://github.com/openai-oss-forks/rusty_v8/tree/90a65f887a0c0f048f3784afbcb320b373c8a2e0), only the pinned wrapper sources. Its upstream submodules are recorded below, not re-vendored.
- Upstream and third-party copyright and license notices are retained. The modified files carry notices; the notices are the only changes made for this source import itself.

## Already-applied changes

- `codex-rs/Cargo.lock`: Regenerated the dependency lock for the 0.178.0 Termux build.
- `codex-rs/Cargo.toml`: Use the local cc and Rusty V8 sources for the Termux build.
- `codex-rs/core/src/config/mod.rs`: Default to no startup self-update for this packaged build.
- `codex-rs/features/src/lib.rs`: Disable managed daemon auto-start by default on Android.
- `codex-rs/mxc-sandbox/Cargo.toml`: Do not build mxc-sdk on Android.
- `codex-rs/tui/src/resume_picker.rs`: Show authorized local history across projects in the shared resume picker.
- `codex-rs/vendor/cc/src/lib.rs`: Use target-specific compiler flags in the Termux build.
- `codex-rs/vendor/v8/build.rs`: Support target-specific V8 archive and bindings overrides.

The resume picker shows authorized local history across working directories. The native account checks, session ownership, Fork behavior, remote/Cloud/Dot paths, and UI controls are unchanged by this history change. No account-unscoping option is included.

## Verification

The compiled Termux package was tested in an Android ARM64 emulator. Three ways of opening the resume picker showed the same six authorized synthetic records and excluded three records belonging to a different account or workspace. The current-directory view and Fork retained their original behavior. This is not physical-device or end-to-end remote service coverage. This source import itself was not rebuilt.

## Original Rusty V8 submodule pins

These pins are from the pinned wrapper tree. Building V8 itself requires its upstream checkout/toolchain rather than the vendored wrapper alone; the Termux build used a separately built, target-matched V8 static library and generated bindings, not included here.

- `build`: `2c779f961da7f5632d6836113112179e67938868`
- `buildtools`: `0d8a204ff274ee12fa9ace5e3ffd8e5fbcb54926`
- `third_party/abseil-cpp`: `d16e32215c3ab90ba57c2e904a5344d85c7353e4`
- `third_party/dragonbox/src`: `beeeef91cf6fef89a4d4ba5e95d47ca64ccb3a44`
- `third_party/fast_float/src`: `34164f547b7df3f5d794ff67e9f885c36819ebfc`
- `third_party/fp16/src`: `782eea126dc5c755827be751a099eb01826175cf`
- `third_party/highway/src`: `2607d3b5b0113992fe84d3848859eae13b3b52c1`
- `third_party/icu`: `d578f2e8b7bd5938e21cfb6bf15c079e0aa5b738`
- `third_party/jinja2`: `c3027d884967773057bf74b957e3fea87e5df4d7`
- `third_party/libc++/src`: `b16984ce99c702355a5b2b4c52574e82cec41fb9`
- `third_party/libc++abi/src`: `8f11bb1d4438d0239d0dfc1bd9456a9f31629dda`
- `third_party/libunwind/src`: `1fd455816c724182cf8736811182bf0c37b03035`
- `third_party/llvm-libc/src`: `75ae50cd48c8a9d70f552ccff040029968778da9`
- `third_party/markupsafe`: `4256084ae14175d38a3ff7d739dca83ae49ccec6`
- `third_party/partition_alloc`: `ff3b8b885b8374cbd3902642d94dc737bda93d5d`
- `third_party/rust`: `afbc96607d0e659715d803cc099607dd1737fc41`
- `third_party/simdutf`: `f7356eed293f8208c40b3c1b344a50bd70971983`
- `tools/clang`: `56a7ab321b6840e949e3acf5f4528dadc6cb05bc`
- `tools/win`: `faefd1b6fa9eeb033ad6fe60368ccb9bf908cbd0`
- `v8`: `c4ca1eccb90c5464d826b7713dc27178a53b0cfe`
