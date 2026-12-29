import { Link } from "react-router-dom";
import { Compass } from "lucide-react";
import { Button } from "@/components/ui/button";
import { homeFor, useAuth } from "@/lib/auth";

export default function NotFound() {
  const { me } = useAuth();
  return (
    <div className="grid min-h-screen place-items-center bg-bg px-5 text-center">
      <div>
        <Compass className="mx-auto size-10 text-gold" />
        <h1 className="mt-4 text-2xl font-semibold text-fg">This page isn't on the map</h1>
        <p className="mt-2 text-fg-2">The link may be broken or the page may have moved.</p>
        <Button asChild className="mt-6"><Link to={me ? homeFor(me) : "/"}>{me ? "Back to Dashboard" : "Back to home"}</Link></Button>
      </div>
    </div>
  );
}
