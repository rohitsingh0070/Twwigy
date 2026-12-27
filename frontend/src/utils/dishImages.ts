import dishImagesMap from "../data/dishImages.json";

const DISH_IMAGE_LOOKUP: Record<string, string> = Object.fromEntries(
  Object.entries(dishImagesMap).map(([k, v]) => [k.toLowerCase(), v])
);

export function getDishImage(dishName: string, cuisine = ""): string {
  const base = dishName.replace(/\s*\([^)]*\)\s*$/, "").trim().toLowerCase();
  if (DISH_IMAGE_LOOKUP[base]) return DISH_IMAGE_LOOKUP[base];

  if (base.includes("medu vada")) return "/images/dishes/idli-vada.jpg";
  if (base.includes("jeera rice")) return "/images/dishes/dal-makhani.jpg";
  if (base.includes("manchurian")) return "/images/cuisines/chinese.jpg";
  if (base.includes("grilled chicken")) return "/images/cuisines/healthy.jpg";
  if (base.includes("biryani")) return "/images/cuisines/biryani.jpg";
  if (base.includes("dosa")) return "/images/cuisines/south-indian.jpg";
  if (base.includes("paneer")) return "/images/cuisines/north-indian.jpg";

  const key = cuisine.toLowerCase();
  if (key.includes("biryani")) return "/images/cuisines/biryani.jpg";
  if (key.includes("south")) return "/images/cuisines/south-indian.jpg";
  if (key.includes("chinese")) return "/images/cuisines/chinese.jpg";
  if (key.includes("dessert")) return "/images/cuisines/desserts.jpg";
  if (key.includes("seafood")) return "/images/cuisines/seafood.jpg";
  if (key.includes("street")) return "/images/cuisines/street-food.jpg";
  if (key.includes("healthy")) return "/images/cuisines/healthy.jpg";
  return "/images/cuisines/north-indian.jpg";
}
