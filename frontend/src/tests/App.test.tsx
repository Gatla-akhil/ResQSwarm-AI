import { describe, expect, it } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { LANGUAGE_NAMES, TRANSLATIONS, translate } from "../i18n/translations";
import { LoginView } from "../components/LoginView";

describe("ResQSwarm i18n & UI Components", () => {
  it("supports all 8 required languages with distinct translations", () => {
    const langs = Object.keys(LANGUAGE_NAMES);
    expect(langs).toEqual(["en", "hi", "te", "ta", "kn", "ml", "bn", "mr"]);
    for (const lang of langs) {
      expect(TRANSLATIONS[lang as keyof typeof TRANSLATIONS].nav_overview).toBeTruthy();
      expect(TRANSLATIONS[lang as keyof typeof TRANSLATIONS].nav_agents).toBeTruthy();
    }
    expect(translate("hi", "nav_overview")).toBe("अवलोकन");
    expect(translate("te", "nav_overview")).toBe("అవలోకనం");
  });

  it("renders LoginView with quick demo role buttons and language switcher", () => {
    let selectedLang = "en";
    render(
      <LoginView
        language="en"
        onLanguageChange={(l) => {
          selectedLang = l;
        }}
        onAuthenticated={() => {}}
      />
    );
    expect(screen.getByText("Command Centre Sign In")).toBeInTheDocument();
    expect(screen.getByText("Super Admin")).toBeInTheDocument();
    expect(screen.getByText("Coordinator")).toBeInTheDocument();
    expect(screen.getByText("Relief Centre")).toBeInTheDocument();

    const select = screen.getByLabelText("Language");
    fireEvent.change(select, { target: { value: "hi" } });
    expect(selectedLang).toBe("hi");
  });
});
