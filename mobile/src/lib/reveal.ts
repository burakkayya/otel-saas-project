import { createContext, use } from "react";
import type { ComponentRef } from "react";
import type { View } from "react-native";

/** Hatalı alanı görünür yere kaydırır; ekran gövdesi (Frame) sağlar. */
export const RevealContext = createContext<(field: ComponentRef<typeof View>) => void>(() => {});
export const useReveal = () => use(RevealContext);
