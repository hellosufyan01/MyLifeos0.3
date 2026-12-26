# Android test app

The `android` workflow builds an app file (APK) that can be installed on a phone. It uses GitHub's free runners and needs no Expo account.

## Install it

1. Open the newest **MyLife Test for Android** on the repository's **Releases** page. No GitHub account is needed. Builds that were not released are under **Actions**, **android**, **Artifacts**, and need a GitHub sign-in.
2. Download `MyLifeOS-test.apk`.
3. Open it on the phone. Android asks once whether to allow installs from the app you opened it with. Turn that off again afterwards.
4. The app is called **MyLife Test**. An icon called **MyLife OS** is the website, if it was installed from the browser.
5. In the app, open **Account and server**, enter the server address with `https://`, press **Use this server**, and sign in.

The app refuses servers without encryption, so it cannot use a laptop on the same Wi-Fi. It needs a hosted server.

## What the emulator check covers

`tests/android_check.py` runs the same code against a real server: create an account, add a task, add another in airplane mode, close and reopen the app while offline, reconnect, and receive a notification in the background. It also checks that the app asks for no storage or overlay permission and that nothing crashed.

It does not cover a physical phone, battery-saving modes of phone makers, or reminders over several days.

## Limits

- The APK is signed with React Native's public test key. Anyone can sign with that key, so install the file only from this repository's own workflow, and never publish it. A store release needs a private key.
- The emulator build allows unencrypted connections, because its test server runs next to it. The phone build does not.

## Publish a new test version

Add the label `publish-android-test` to the pull request, after its **android** check has passed. The file from that run is published unchanged. Publishing is the owner's decision.
