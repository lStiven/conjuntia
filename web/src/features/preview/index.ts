// Example screens and cards for the sections that are not connected yet. A leaf feature: it
// imports no other feature, so the shells can compose it without cycles.
import "./preview.css";

export { PreviewScreen } from "./PreviewScreen";
export { PreviewCardView, SampleTag } from "./PreviewCard";
export {
  COMMUNITY_PREVIEWS,
  PLATFORM_PREVIEWS,
  PLATFORM_SUMMARY_CARDS,
  SUMMARY_CARDS,
  type CommunityPreviewSlug,
  type PlatformPreviewSlug,
} from "./data";
export { texts as previewTexts } from "./texts";
