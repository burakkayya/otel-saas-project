package com.otelradar.app;

import android.net.Uri;
import android.os.Bundle;
import android.webkit.CookieManager;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import androidx.activity.OnBackPressedCallback;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.BridgeWebViewClient;
import java.util.Arrays;
import java.util.List;

public class MainActivity extends BridgeActivity {

    /** Bu ekranlarda geri tuşu uygulamayı arka plana alır. */
    private static final List<String> ROOTS = Arrays.asList("/panel", "/giris", "/admin", "/offline.html");

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (bridge == null) return;

        // Capacitor sunucunun her hata yanıtında (yanlış parola: 401) çevrimdışı ekranını açar.
        // Sitenin kendi hata sayfaları görünsün; yalnız sunucuya ulaşılamıyorsa çevrimdışı ekranı açılsın.
        bridge.setWebViewClient(new BridgeWebViewClient(bridge) {
            @Override
            public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
                int status = response.getStatusCode();
                if (status >= 502 && status <= 504) super.onReceivedHttpError(view, request, response);
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                super.onPageFinished(view, url);
                // Giriş ve çıkış hemen diske yazılsın; yoksa çıkıştan hemen sonra kapatılan uygulama oturumla açılıyor.
                CookieManager.getInstance().flush();
            }
        });

        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                WebView web = bridge.getWebView();
                String url = web.getUrl();
                String path = url == null ? null : Uri.parse(url).getPath();
                if (path == null || ROOTS.contains(path) || !web.canGoBack()) moveTaskToBack(true);
                else web.goBack();
            }
        });
    }

    @Override
    public void onPause() {
        super.onPause();
        CookieManager.getInstance().flush(); // hemen kapatılırsa oturum kaybolmasın
    }
}
