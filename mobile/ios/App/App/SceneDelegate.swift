import UIKit
import Capacitor
import WebKit

/// iPhone'da geri tuşu yok: kenardan kaydırınca önceki ekrana dönülür.
class OtelRadarViewController: CAPBridgeViewController {
    private var loading: LoadingDelegate? // web görünümü temsilcisini zayıf tutar

    override func capacitorDidLoad() {
        webView?.allowsBackForwardNavigationGestures = true
        guard let original = webView?.navigationDelegate as? WebViewDelegationHandler else { return }
        loading = LoadingDelegate(original)
        webView?.navigationDelegate = loading
    }
}

/// Capacitor çevrimdışı ekranını iptal edilen yüklemelerde de açar, sunucunun 502-504 yanıtında ise hiç açmaz.
/// İkisi burada düzeltilir; geri kalan her şey Capacitor'a gider.
final class LoadingDelegate: NSObject, WKNavigationDelegate {
    private let original: WebViewDelegationHandler

    init(_ original: WebViewDelegationHandler) { self.original = original }

    override func responds(to selector: Selector!) -> Bool { super.responds(to: selector) || original.responds(to: selector) }
    override func forwardingTarget(for selector: Selector!) -> Any? { original }

    private func cancelled(_ error: Error) -> Bool { (error as NSError).domain == NSURLErrorDomain && (error as NSError).code == NSURLErrorCancelled }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        if !cancelled(error) { original.webView(webView, didFail: navigation, withError: error) }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        if !cancelled(error) { original.webView(webView, didFailProvisionalNavigation: navigation, withError: error) }
    }

    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        let status = (response.response as? HTTPURLResponse)?.statusCode ?? 200
        decisionHandler(response.isForMainFrame && (502...504).contains(status) ? .cancel : .allow) // iptal, çevrimdışı ekranını açar
    }
}

class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options connectionOptions: UIScene.ConnectionOptions) {
        guard let windowScene = scene as? UIWindowScene else { return }

        window = UIWindow(windowScene: windowScene)
        window?.rootViewController = OtelRadarViewController()
        window?.makeKeyAndVisible()

        SceneDelegateProxy.shared.scene(scene, willConnectTo: session, options: connectionOptions)
    }

    func scene(_ scene: UIScene, openURLContexts URLContexts: Set<UIOpenURLContext>) {
        SceneDelegateProxy.shared.scene(scene, openURLContexts: URLContexts)
    }

    func scene(_ scene: UIScene, continue userActivity: NSUserActivity) {
        SceneDelegateProxy.shared.scene(scene, continue: userActivity)
    }
}
