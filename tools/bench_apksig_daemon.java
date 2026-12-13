import com.android.apksig.ApkSigner;
import com.android.apksig.ApkVerifier;
import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.security.Key;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.PrivateKey;
import java.security.cert.Certificate;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HexFormat;
import java.util.List;

/** Isolated P1-6 D1 candidate: resident JVM process using the SDK apksig API. */
public final class BenchApksigDaemon {
    private static String decode(String value) {
        return new String(Base64.getUrlDecoder().decode(value), StandardCharsets.UTF_8);
    }

    private static String encode(String value) {
        return Base64.getUrlEncoder().withoutPadding().encodeToString(value.getBytes(StandardCharsets.UTF_8));
    }

    private static void reply(String value) {
        System.out.println(value);
        System.out.flush();
    }

    private static String error(String message) {
        return "ERR\t" + encode(message == null ? "unspecified Java error" : message);
    }

    private static ApkSigner.SignerConfig loadSigner(String path, String password, String alias) throws Exception {
        KeyStore store = KeyStore.getInstance("PKCS12");
        try (FileInputStream input = new FileInputStream(path)) {
            store.load(input, password.toCharArray());
        }
        Key key = store.getKey(alias, password.toCharArray());
        if (!(key instanceof PrivateKey)) {
            throw new IllegalArgumentException("PKCS#12 alias does not contain a private key");
        }
        List<X509Certificate> certificates = new ArrayList<>();
        Certificate[] chain = store.getCertificateChain(alias);
        if (chain == null || chain.length == 0) {
            throw new IllegalArgumentException("PKCS#12 alias has no certificate chain");
        }
        for (Certificate certificate : chain) {
            if (!(certificate instanceof X509Certificate)) {
                throw new IllegalArgumentException("PKCS#12 contains a non-X.509 certificate");
            }
            certificates.add((X509Certificate) certificate);
        }
        return new ApkSigner.SignerConfig.Builder(alias, (PrivateKey) key, certificates).build();
    }

    private static void sign(ApkSigner.SignerConfig signer, String input, String output) throws Exception {
        ApkSigner signerOperation = new ApkSigner.Builder(List.of(signer))
                .setInputApk(new File(input))
                .setOutputApk(new File(output))
                .setMinSdkVersion(24)
                .setV1SigningEnabled(false)
                .setV2SigningEnabled(true)
                .setV3SigningEnabled(true)
                .setV4SigningEnabled(false)
                .setCreatedBy("c2a P1-6 D1 apksig benchmark")
                .build();
        signerOperation.sign();
    }

    private static String verify(String path) throws Exception {
        ApkVerifier.Result result = new ApkVerifier.Builder(new File(path))
                .setMinCheckedPlatformVersion(24)
                .build()
                .verify();
        if (!result.isVerified()) {
            throw new IllegalStateException("apksig rejected APK: " + result.getErrors());
        }
        boolean v2 = result.isVerifiedUsingV2Scheme();
        boolean v3 = result.isVerifiedUsingV3Scheme();
        List<String> digests = new ArrayList<>();
        MessageDigest sha256 = MessageDigest.getInstance("SHA-256");
        for (X509Certificate certificate : result.getSignerCertificates()) {
            String digest = HexFormat.of().formatHex(sha256.digest(certificate.getEncoded()));
            if (!digests.contains(digest)) {
                digests.add(digest);
            }
        }
        if (digests.isEmpty()) {
            throw new IllegalStateException("apksig returned no signer certificate");
        }
        return "OK_VERIFY\t" + v2 + "\t" + v3 + "\t" + String.join(",", digests);
    }

    public static void main(String[] args) throws Exception {
        BufferedReader input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        String init = input.readLine();
        if (init == null) {
            return;
        }
        ApkSigner.SignerConfig signer;
        try {
            String[] fields = init.split("\\t", -1);
            if (fields.length != 4 || !"INIT".equals(fields[0])) {
                throw new IllegalArgumentException("expected INIT command");
            }
            signer = loadSigner(decode(fields[1]), decode(fields[2]), decode(fields[3]));
            reply("OK_INIT");
        } catch (Exception exception) {
            reply(error(exception.getMessage()));
            return;
        }

        String command;
        while ((command = input.readLine()) != null) {
            try {
                String[] fields = command.split("\\t", -1);
                if (fields.length == 3 && "SIGN".equals(fields[0])) {
                    sign(signer, decode(fields[1]), decode(fields[2]));
                    reply("OK_SIGN");
                } else if (fields.length == 2 && "VERIFY".equals(fields[0])) {
                    reply(verify(decode(fields[1])));
                } else if ("STOP".equals(command)) {
                    reply("OK_STOP");
                    return;
                } else {
                    throw new IllegalArgumentException("unknown daemon command");
                }
            } catch (Exception exception) {
                reply(error(exception.getMessage()));
            }
        }
    }
}
