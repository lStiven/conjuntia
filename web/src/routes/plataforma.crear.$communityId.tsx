import { createFileRoute } from "@tanstack/react-router";
import { FirstAdministratorPage } from "../features/platform";

// Screen 1.0, step 2: its own address, so the platform can come back once the person activates.
export const Route = createFileRoute("/plataforma/crear/$communityId")({
  component: FirstAdministratorPage,
});
