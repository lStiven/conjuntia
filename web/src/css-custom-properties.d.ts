/** A CSS custom property name, such as `--swatch`. */
export type CustomProperty = `--${string}`;

// Lets a component pass a CSS custom property (`style={{ "--swatch": color }}`) without a cast.
declare module "react" {
  interface CSSProperties {
    [property: CustomProperty]: string | number;
  }
}
