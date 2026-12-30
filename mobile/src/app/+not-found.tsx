import { Redirect } from "expo-router";

/** Bilinmeyen bağlantı uygulamayı açtıysa ana ekrana dönülür. */
export default function NotFound() {
  return <Redirect href="/" />;
}
