import { Moon, Sun } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Button, Logo, MiniWorkflow } from "@/components/ui";
import { useTheme } from "@/lib/theme";

export function AuthLayout({
  children,
  title,
  subtitle,
}: {
  children: React.ReactNode;
  title?: React.ReactNode;
  subtitle?: string;
}) {
  const { light, toggleTheme } = useTheme();
  return (
    <div className="auth">
      <div className="authBrand">
        <Link to="/" aria-label="FlowPilot home">
          <Logo />
        </Link>
        <div>
          <Badge>BUILT FOR RELIABILITY</Badge>
          <h1>
            {title ?? (
              <>
                Automate the boring work.
                <br />
                <em>Keep the control.</em>
              </>
            )}
          </h1>
          <p>{subtitle ?? "Build once. Know exactly what happened, every time."}</p>
        </div>
        <MiniWorkflow />
        <blockquote>
          Every run is recorded step by step. Temporary failures retry on their own, and anything that still fails lands in
          one list with a plain-language explanation.
          <footer>
            <b>No silent failures</b>
            <span>The promise FlowPilot is built around</span>
          </footer>
        </blockquote>
      </div>
      <div className="authForm">
        <Button variant="ghost" className="themeToggle" onClick={toggleTheme}>
          {light ? <Moon /> : <Sun />}
        </Button>
        {children}
      </div>
    </div>
  );
}
