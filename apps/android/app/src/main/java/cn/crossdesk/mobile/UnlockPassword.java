package cn.crossdesk.mobile;

import android.content.Context;
import android.hardware.biometrics.BiometricPrompt;
import android.os.Build;
import android.os.CancellationSignal;

/** Keystore-backed host unlock password, typed only after a local biometric check. */
final class UnlockPassword {
    private static final String SCOPE = "host-unlock:v1";
    private UnlockPassword() {}

    static String load(Context context) throws Exception {
        return new SecretStore(context).get(SCOPE);
    }

    static void save(Context context, String password) throws Exception {
        SecretStore store = new SecretStore(context);
        if (password.isEmpty()) store.remove(SCOPE);
        else store.put(SCOPE, password);
    }

    /** Starts the system prompt; returns false when the platform has no biometric prompt. */
    static boolean confirm(Context context, Runnable unlocked) {
        if (Build.VERSION.SDK_INT < 28) return false;
        BiometricPrompt prompt = new BiometricPrompt.Builder(context)
                .setTitle(L10n.tr("解锁电脑"))
                .setSubtitle(L10n.tr("验证指纹或锁屏密码后自动输入"))
                .setDeviceCredentialAllowed(true)
                .build();
        prompt.authenticate(new CancellationSignal(), context.getMainExecutor(),
                new BiometricPrompt.AuthenticationCallback() {
                    @Override
                    public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult result) {
                        unlocked.run();
                    }
                });
        return true;
    }
}
