import { useEffect, useState } from "react";
import { UserRound, Sun, Moon, MoonStar, Monitor, ChevronDown, Check } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuTrigger, DropdownMenuContent, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuRadioGroup, DropdownMenuRadioItem } from "@/components/ui/dropdown-menu";

type Theme = "light" | "dark" | "night" | "system";
const themes: { value: Theme; label: string; icon: typeof Sun }[] = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "night", label: "Night", icon: MoonStar },
  { value: "system", label: "Use device setting", icon: Monitor },
];

export function AppearanceMenu() {
  const [theme, setTheme] = useState<Theme>("light");
  useEffect(() => {
    const saved = localStorage.getItem("planner-appearance");
    if (saved === "light" || saved === "dark" || saved === "night" || saved === "system") setTheme(saved);
    else setTheme("system");
  }, []);
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    function apply() {
      const resolved = theme === "system" ? (media.matches ? "dark" : "light") : theme;
      document.documentElement.classList.toggle("dark", resolved !== "light");
      document.documentElement.dataset["theme"] = resolved;
      document.documentElement.style.colorScheme = resolved === "light" ? "light" : "dark";
    }
    apply(); media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [theme]);

  return <DropdownMenu>
    <DropdownMenuTrigger asChild><Button variant="ghost" className="account-trigger" aria-label="Profile and appearance">
      <span className="account-avatar"><UserRound aria-hidden="true" /></span><span className="account-name">Student<span>Your workspace</span></span><ChevronDown aria-hidden="true" />
    </Button></DropdownMenuTrigger>
    <DropdownMenuContent align="end" className="appearance-menu">
      <DropdownMenuLabel>Student workspace</DropdownMenuLabel>
      <DropdownMenuSeparator />
      <DropdownMenuLabel className="text-muted-foreground text-xs">Appearance</DropdownMenuLabel>
      <DropdownMenuRadioGroup value={theme} onValueChange={(value) => {
        if (value !== "light" && value !== "dark" && value !== "night" && value !== "system") return;
        setTheme(value); localStorage.setItem("planner-appearance", value);
      }}>
        {themes.map(({ value, label, icon: Icon }) => <DropdownMenuRadioItem key={value} value={value}><Icon aria-hidden="true" />{label}{theme === value && <Check aria-hidden="true" className="ml-auto" />}</DropdownMenuRadioItem>)}
      </DropdownMenuRadioGroup>
    </DropdownMenuContent>
  </DropdownMenu>;
}