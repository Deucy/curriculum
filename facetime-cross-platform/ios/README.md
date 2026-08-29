# iOS client setup

Xcode's project format (`.xcodeproj`) isn't practical to hand-author as text,
so this directory ships Swift sources + a `Podfile` rather than a full
project. To build:

1. Open Xcode → **File → New → Project → iOS → App**.
   - Product Name: `FaceTimeCross`
   - Interface: **SwiftUI**
   - Language: **Swift**
   - Save it into this `ios/` directory (so the generated `FaceTimeCross.xcodeproj`
     sits next to this `Podfile`).
2. Delete the placeholder `ContentView.swift` and `FaceTimeCrossApp.swift`
   Xcode generated, and drag the files from `FaceTimeCross/` in this repo
   into the Xcode project (check "Copy items if needed").
3. Add the two keys from `FaceTimeCross/Info.plist.additions.xml` to the
   generated `Info.plist` (camera/microphone usage descriptions — iOS will
   refuse to grant permission without them).
4. Install CocoaPods dependencies:
   ```sh
   cd ios
   pod install
   ```
   Then open `FaceTimeCross.xcworkspace` (not `.xcodeproj`) from now on.
5. Build and run on a **physical device** (the simulator has no camera).

See the top-level `../README.md` for the signaling protocol and how this
client talks to the Android client and the signaling server.
