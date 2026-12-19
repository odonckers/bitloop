#!/usr/bin/env bash
# Builds what the Swift package at the repository's root needs: the
# XCFramework crates/botd-loop-ffi/build/BotdLoopFFI.xcframework, and the generated
# bindings in crates/botd-loop-ffi/swift/Sources/BotdLoop/Generated. Both are ignored by
# git. macOS with Xcode only.
#
# Slices: iPhone (arm64), the iOS simulator on Apple silicon (arm64), and
# macOS on Apple silicon (arm64), for `swift test`.
set -euo pipefail

cd "$(dirname "$0")/.."

export IPHONEOS_DEPLOYMENT_TARGET=15.0
export MACOSX_DEPLOYMENT_TARGET=12.0

targets=(aarch64-apple-ios aarch64-apple-ios-sim aarch64-apple-darwin)
rustup target add "${targets[@]}"
for target in "${targets[@]}"; do
    cargo build --locked --release --lib --target "$target"
done

lib=libbotd_loop_ffi.a
scripts/swift-bindings.sh "../../target/aarch64-apple-darwin/release/$lib"

headers=build/headers
rm -rf "$headers" build/BotdLoopFFI.xcframework
mkdir -p "$headers"
cp build/swift/BotdLoopFFI.h build/swift/module.modulemap "$headers/"

args=()
for target in "${targets[@]}"; do
    args+=(-library "../../target/$target/release/$lib" -headers "$headers")
done
xcodebuild -create-xcframework "${args[@]}" -output build/BotdLoopFFI.xcframework

generated=swift/Sources/BotdLoop/Generated
mkdir -p "$generated"
cp build/swift/BotdLoop.swift "$generated/"
echo "Built crates/botd-loop-ffi/build/BotdLoopFFI.xcframework and crates/botd-loop-ffi/$generated/BotdLoop.swift"
