# Windows installer acceptance test

Use a disposable Windows x64 VM and a standard user account. Keep a clean snapshot. Test the installer separately from the portable build and the development checkout.

1. Copy only the installer into the VM. Compare its SHA-256 digest with the build record. Check its signature and version in Properties. Stop on a digest mismatch. Follow the local policy for unsigned executables.
2. Check that port 8503 is free. Disconnect the network, run Setup, and launch the installed shortcut. Skip optional dependency installation and choose Advanced. Expect the license page and a responsive window. Check the local service with `Invoke-RestMethod http://127.0.0.1:8503/_stcore/health`. Expect `ok`.
3. Launch a second instance. Expect a port warning and no disruption to the first instance. Close the first window. Confirm the listener disappears and the bundled Python child exits. Launch again from the shortcut.
4. Restore the snapshot. Repeat online and let optional dependencies finish. Confirm Easy mode is available. Use a disposable configuration and a low-privilege test account. Avoid production data. Verify that a service failure produces a useful error and that retry works.
5. On a separate snapshot with Docker available, test local image loading, startup and shutdown. Confirm both services respond. Repeat without Docker and check the launcher explains the missing dependency.
6. Install the previous release, then the candidate. Verify the displayed version and preservation of test settings. Uninstall from Installed apps. Check shortcuts, processes, listeners and user-created files. Record any leftovers before restoring the snapshot.

Record the installer filename, SHA-256, Windows build, account type, network state, actual result and screenshots for failures. Redact secrets. Do not mark an untested step as passed.

## Easy mode regression checks

Use a fresh extraction. Let the initial setup finish online. Confirm the bundled interpreter can import the component before running the application.

```powershell
.\resources\python\python.exe -c "from streamlit_cookies_manager import EncryptedCookieManager"
```

Choose Easy mode and run on an unused port. Chromium download URLs may appear in the logs. The launcher must wait for its own Streamlit process and display only the local address. Verify the app page renders without an import exception. Repeat on another port and confirm the URL follows the selection. Stop the application and verify the port is released.

Run automated startup tests from the repository root with `biolancher\script\windows_gui_v2\python\python.exe -B -m unittest -v easy_startup_tests`.
