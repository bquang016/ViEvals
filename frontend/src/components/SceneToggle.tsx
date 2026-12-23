import { Snowflake, Sun } from "lucide-react";
import { messages } from "../i18n/messages";
import { useAppStore } from "../store/useAppStore";
import { Button } from "./ui";

export const sceneIllustrations = {
  default: "/vieval-workbench.svg",
  christmas: "/vieval-winter.svg",
};

export const sceneBrandIcon = {
  default: "/vieval-logo.png",
  christmas: "/vieval-christmas-icon.png",
};

export const sceneBrandWordmark = {
  default: "/vieval-wordmark-light.png",
  christmas: "/vieval-christmas-wordmark.png",
};

export const sceneBrandLockup = {
  default: "/vieval-lockup-light.png",
  christmas: "/vieval-christmas-lockup.png",
};

export function SceneToggle() {
  const { locale, scene, setScene } = useAppStore();
  const t = messages[locale];
  const isChristmas = scene === "christmas";

  return (
    <Button
      size="sm"
      variant="secondary"
      aria-label={isChristmas ? t.switchToDefaultScene : t.switchToChristmasScene}
      onClick={() => setScene(isChristmas ? "default" : "christmas")}
    >
      {isChristmas ? (
        <Snowflake className="h-3.5 w-3.5" aria-hidden="true" />
      ) : (
        <Sun className="h-3.5 w-3.5" aria-hidden="true" />
      )}
      {isChristmas ? t.christmasScene : t.defaultScene}
    </Button>
  );
}
