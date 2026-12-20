// swift-tools-version:5.9
// botd-loop, botd's agent loop, for Swift: chat with a model provider
// directly from an iPhone or Mac app. The Rust core is in crates/.
//
// Build the XCFramework and the generated bindings first, on macOS:
// crates/botd-loop-ffi/scripts/build-xcframework.sh. A release will point the binary
// target at the XCFramework attached to the release, by url and checksum,
// and commit the generated bindings at its tag. See crates/botd-loop-ffi/README.md.

import PackageDescription

let package = Package(
    name: "BotdLoop",
    platforms: [.iOS(.v15), .macOS(.v12)],
    products: [
        .library(name: "BotdLoop", targets: ["BotdLoop"]),
    ],
    targets: [
        .binaryTarget(
            name: "BotdLoopFFI",
            path: "crates/botd-loop-ffi/build/BotdLoopFFI.xcframework"
        ),
        .target(
            name: "BotdLoop",
            dependencies: ["BotdLoopFFI"],
            path: "crates/botd-loop-ffi/swift/Sources/BotdLoop",
            linkerSettings: [
                .linkedFramework("CoreFoundation"),
                .linkedFramework("Security"),
                .linkedFramework("SystemConfiguration"),
            ]
        ),
        .testTarget(
            name: "BotdLoopTests",
            dependencies: ["BotdLoop"],
            path: "crates/botd-loop-ffi/swift/Tests/BotdLoopTests"
        ),
    ]
)
