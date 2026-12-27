import React, { useCallback, useEffect, useRef, useState } from "react";
import { CartPanel } from "./components/cart/CartPanel";
import { AuthScreen } from "./components/layout/AuthScreen";
import { OrderTracker } from "./components/order/OrderTracker";
import { ApiTokensPage } from "./components/tokens/ApiTokensPage";
import dishImagesMap from "./data/dishImages.json";
import { useVoiceCommand } from "./hooks/useVoiceCommand";
import { api } from "./services/api";
import { speakGenieReply, stopSpeaking } from "./utils/voiceTts";
import type {
  CartResponse,
  DietType,
  DishSummary,
  OrderPreviewResponse,
  OrderResponse,
  RestaurantMenuResponse,
  RestaurantSummary,
  ToolTraceEntry,
  UserMe,
} from "./types/api";

type TabKey = "home" | "chat" | "orders" | "profile" | "tokens";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  intent?: string | null;
  language?: string;
  restaurants?: RestaurantSummary[];
  dishes?: DishSummary[];
  previewSummary?: OrderPreviewResponse | null;
  addedCartSummary?: CartResponse | null;
  approvalState?: string;
  toolTrace?: ToolTraceEntry[];
}

const SUGGESTED_PROMPTS = [
  "Biryani order kar doo",
  "Spicy food under ₹300",
  "Jain food near me",
  "Order Place",
];

const FOOD_OPTIONS = [
  { label: "Biryani", query: "biryani", image: "/images/cuisines/biryani.jpg" },
  { label: "Dosa", query: "dosa", image: "/images/cuisines/south-indian.jpg" },
  { label: "North Indian", query: "paneer", image: "/images/cuisines/north-indian.jpg" },
  { label: "Chinese", query: "noodles", image: "/images/cuisines/chinese.jpg" },
  { label: "Dessert", query: "gulab jamun", image: "/images/cuisines/desserts.jpg" },
  { label: "Pav Bhaji", query: "pav bhaji", image: "/images/dishes/pav-bhaji.jpg" },
  { label: "Idli", query: "idli", image: "/images/dishes/idli-vada.jpg" },
  { label: "Dal Makhani", query: "dal makhani", image: "/images/dishes/dal-makhani.jpg" },
  { label: "Chole Bhature", query: "chole bhature", image: "/images/dishes/chole-bhature.jpg" },
  { label: "Vada Pav", query: "vada pav", image: "/images/dishes/vada-pav.jpg" },
  { label: "Aloo Paratha", query: "aloo paratha", image: "/images/dishes/aloo-paratha.jpg" },
  { label: "Lemon Rice", query: "lemon rice", image: "/images/dishes/lemon-rice.jpg" },
  { label: "Rasmalai", query: "rasmalai", image: "/images/dishes/rasmalai.jpg" },
  { label: "Brownie", query: "brownie", image: "/images/dishes/chocolate-brownie.jpg" },
  { label: "Prawn Curry", query: "prawn", image: "/images/cuisines/seafood.jpg" },
  { label: "Salad", query: "salad", image: "/images/cuisines/healthy.jpg" },
];

function cuisineTheme(cuisine: string): { bg: string; label: string; image: string } {
  const key = cuisine.toLowerCase();
  if (key.includes("biryani")) {
    return { bg: "linear-gradient(120deg, #b91c1c, #ea580c)", label: "Biryani", image: "/images/cuisines/biryani.jpg" };
  }
  if (key.includes("south")) {
    return { bg: "linear-gradient(120deg, #0f766e, #16a34a)", label: "South Indian", image: "/images/cuisines/south-indian.jpg" };
  }
  if (key.includes("north")) {
    return { bg: "linear-gradient(120deg, #c2410c, #f59e0b)", label: "North Indian", image: "/images/cuisines/north-indian.jpg" };
  }
  if (key.includes("chinese")) {
    return { bg: "linear-gradient(120deg, #9f1239, #e11d48)", label: "Chinese", image: "/images/cuisines/chinese.jpg" };
  }
  if (key.includes("dessert")) {
    return { bg: "linear-gradient(120deg, #a21caf, #ec4899)", label: "Desserts", image: "/images/cuisines/desserts.jpg" };
  }
  if (key.includes("seafood")) {
    return { bg: "linear-gradient(120deg, #0369a1, #06b6d4)", label: "Seafood", image: "/images/cuisines/seafood.jpg" };
  }
  if (key.includes("street")) {
    return { bg: "linear-gradient(120deg, #b45309, #f97316)", label: "Street Food", image: "/images/cuisines/street-food.jpg" };
  }
  if (key.includes("healthy")) {
    return { bg: "linear-gradient(120deg, #15803d, #22c55e)", label: "Healthy", image: "/images/cuisines/healthy.jpg" };
  }
  return { bg: "linear-gradient(120deg, #fc501c, #e23744)", label: cuisine, image: "/images/cuisines/north-indian.jpg" };
}

const DISH_IMAGE_LOOKUP: Record<string, string> = Object.fromEntries(
  Object.entries(dishImagesMap).map(([k, v]) => [k.toLowerCase(), v])
);

function getDishImage(dishName: string, cuisine: string): string {
  const base = dishName.replace(/\s*\([^)]*\)\s*$/, "").trim().toLowerCase();
  if (DISH_IMAGE_LOOKUP[base]) return DISH_IMAGE_LOOKUP[base];

  // Fallback for the 4 dishes without a separate Wikimedia photo
  if (base.includes("medu vada")) return "/images/dishes/idli-vada.jpg";
  if (base.includes("jeera rice")) return "/images/dishes/dal-makhani.jpg";
  if (base.includes("manchurian")) return "/images/cuisines/chinese.jpg";
  if (base.includes("grilled chicken")) return "/images/cuisines/healthy.jpg";
  return cuisineTheme(cuisine).image;
}

function friendlyToolLabel(tool: string, status: string): string {
  const labels: Record<string, string> = {
    search_restaurants: "Found restaurants",
    get_menu: "Loaded menu",
    add_to_cart: "Added to your cart",
    view_cart: "Checked your cart",
    preview_order: "Order summary ready",
    place_order: "Order confirmed",
    track_order: "Updated order status",
    cancel_order: "Order cancelled",
  };
  if (status === "failed") {
    return `Action failed (${tool.replace(/_/g, " ")})`;
  }
  return labels[tool] || tool.replace(/_/g, " ");
}

function buildSpokenSummary(intent: string | null, reply: string, language = "en"): string {
  const isHi = language === "hi";
  const isHinglish = language === "hinglish";
  switch (intent) {
    case "add_to_cart":
    case "update_qty":
      if (isHi) return "सफलतापूर्वक कार्ट में जोड़ दिया गया है। क्या आप और आइटम जोड़ना चाहेंगे या चेकआउट करें?";
      if (isHinglish) return "Successfully aapke cart mein add ho gaya hai. Kya aap aur items add karna chahenge ya checkout karein?";
      return "Successfully added to your cart. Would you like to add more items or proceed to checkout?";
    case "search_food":
    case "discover":
    case "swap_item":
      return reply.split("\n")[0] || (isHinglish ? "Mujhe aapke liye options mil gaye hain." : "I found matching options for you.");
    case "preview_order":
      return isHinglish
        ? "Aapka order summary ready hai. Please review karke confirm karein."
        : "Your order summary is ready. Please review and confirm to place your order.";
    case "confirm_order":
    case "confirm_high_value":
      return isHinglish
        ? "Aapka order successfully place ho gaya hai!"
        : "Your order has been placed successfully!";
    case "cancel_order":
      return isHinglish ? "Aapka order cancel ho gaya hai." : "Your order has been cancelled.";
    case "track_order":
      return isHinglish ? "Aapke order ka status update ho gaya hai." : "Your order status has been updated.";
    case "view_cart":
      return isHinglish ? "Yeh raha aapka cart." : "Here is your cart.";
    default:
      return reply.split("\n")[0] || reply;
  }
}

function getRestaurantTags(r: RestaurantSummary): { hasVeg: boolean; hasJain: boolean; spiceLabel: string | null } {
  const dishes = r.matching_dishes || [];
  const hasVeg = dishes.length > 0 ? dishes.some((d) => d.veg_type === "veg") : r.cuisine !== "Seafood";
  const hasJain = dishes.some((d) => d.jain_friendly);
  let spiceLabel: string | null = null;
  if (dishes.length > 0) {
    const avg = dishes.reduce((s, d) => s + (d.spice_level ?? 0), 0) / dishes.length;
    spiceLabel = avg >= 3.5 ? "Spicy" : avg >= 1.5 ? "Medium Spicy" : "Mild";
  } else if (r.cuisine !== "Desserts" && r.cuisine !== "Healthy") {
    spiceLabel = "Medium Spicy";
  }
  return { hasVeg, hasJain, spiceLabel };
}

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const ALLERGENS = ["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"];

export function App() {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem("twiggy_token"));
  const [user, setUser] = useState<UserMe | null>(null);
  const [tab, setTab] = useState<TabKey>("home");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Chat & voice state
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [speakingMsgId, setSpeakingMsgId] = useState<string | null>(null);
  const lastInputWasVoiceRef = useRef(false);
  const chatEndRef = useRef<HTMLDivElement | null>(null);
  const prevTabRef = useRef<TabKey>(tab);

  const handleTranscribed = useCallback((text: string) => {
    setInput(text);
    lastInputWasVoiceRef.current = true;
  }, []);

  const {
    voiceState,
    voiceError,
    detectedLang,
    toggleRecording,
    clearVoiceError,
  } = useVoiceCommand({
    token,
    onTranscribed: handleTranscribed,
  });

  // Cart & Order state
  const [cart, setCart] = useState<CartResponse | null>(null);
  const [preview, setPreview] = useState<OrderPreviewResponse | null>(null);
  const [orders, setOrders] = useState<OrderResponse[]>([]);
  const [activeOrder, setActiveOrder] = useState<OrderResponse | null>(null);

  // Explore & top search state
  const [restaurants, setRestaurants] = useState<RestaurantSummary[]>([]);
  const [loadingRestaurants, setLoadingRestaurants] = useState(false);
  const [selectedMenu, setSelectedMenu] = useState<RestaurantMenuResponse | null>(null);
  const [filterCity, setFilterCity] = useState("Bengaluru");
  const [filterCuisine, setFilterCuisine] = useState("");
  const [filterMaxPrice, setFilterMaxPrice] = useState("");
  const [topSearch, setTopSearch] = useState("");
  const [selectedFoodQuery, setSelectedFoodQuery] = useState("");
  const [profileMenuOpen, setProfileMenuOpen] = useState(false);
  const profileMenuRef = useRef<HTMLDivElement | null>(null);
  const carouselRef = useRef<HTMLDivElement | null>(null);

  // Smooth swipe/slide-right gesture state to return to Home without clicking a button
  const [dragOffsetX, setDragOffsetX] = useState(0);
  const [isDragging, setIsDragging] = useState(false);
  const dragStartRef = useRef<{ x: number; y: number } | null>(null);
  const wheelLockRef = useRef(0);

  const canSwipeBack =
    tab === "chat" ||
    tab === "orders" ||
    tab === "profile" ||
    tab === "tokens" ||
    (tab === "home" && selectedMenu !== null);

  const goBackSlide = useCallback(() => {
    setDragOffsetX(0);
    setIsDragging(false);
    dragStartRef.current = null;
    if (tab === "home" && selectedMenu) {
      setSelectedMenu(null);
    } else if (tab !== "home") {
      setSelectedMenu(null);
      setTab("home");
    }
  }, [tab, selectedMenu]);

  const handleTouchStart = (e: React.TouchEvent) => {
    if (!canSwipeBack) return;
    const t = e.touches[0];
    dragStartRef.current = { x: t.clientX, y: t.clientY };
    setIsDragging(true);
  };

  const handleTouchMove = (e: React.TouchEvent) => {
    if (!canSwipeBack || !dragStartRef.current) return;
    const t = e.touches[0];
    const dx = t.clientX - dragStartRef.current.x;
    const dy = Math.abs(t.clientY - dragStartRef.current.y);
    if (dx > 0 && dx > dy * 1.2) {
      setDragOffsetX(Math.min(dx, 260));
    }
  };

  const handleTouchEnd = () => {
    if (dragOffsetX > 90) {
      goBackSlide();
    } else {
      setDragOffsetX(0);
      setIsDragging(false);
      dragStartRef.current = null;
    }
  };

  const handleWheelBack = (e: React.WheelEvent) => {
    if (!canSwipeBack) return;
    // Ignore horizontal scroll inside the food carousel
    if ((e.target as HTMLElement)?.closest?.(".food-carousel-track")) return;
    const now = Date.now();
    if (now - wheelLockRef.current < 500) return;
    if (e.deltaX < -55 && Math.abs(e.deltaX) > Math.abs(e.deltaY) * 1.5) {
      wheelLockRef.current = now;
      goBackSlide();
    }
  };

  // Profile form state
  const [profAddress, setProfAddress] = useState("");
  const [profCity, setProfCity] = useState("Bengaluru");
  const [profDiet, setProfDiet] = useState<DietType>("veg");
  const [profBudget, setProfBudget] = useState("");
  const [profAllergens, setProfAllergens] = useState<string[]>([]);
  const [profSaved, setProfSaved] = useState(false);

  const refreshData = useCallback(async (tok: string) => {
    const [me, cartRes, ordRes] = await Promise.all([
      api.getMe(tok),
      api.getCart(tok),
      api.listOrders(tok),
    ]);
    // Never auto-enter the landing page using an old Guest/Eval token
    if (me.is_eval || me.name.trim().toLowerCase() === "guest foodie") {
      await api.logout().catch(() => {});
      localStorage.removeItem("twiggy_token");
      setToken(null);
      setUser(null);
      return;
    }
    setUser(me);
    setCart(cartRes);
    setOrders(ordRes);
    if (ordRes.length > 0) setActiveOrder(ordRes[0]);
    setProfAddress(me.profile.address || "");
    setProfCity(me.profile.city);
    setProfDiet(me.profile.diet);
    setProfBudget(me.profile.default_budget ? String(me.profile.default_budget) : "");
    setProfAllergens(me.profile.allergens);
    setFilterCity(me.profile.city);
  }, []);

  useEffect(() => {
    if (!token) return;
    refreshData(token).catch(() => {
      localStorage.removeItem("twiggy_token");
      setToken(null);
      setUser(null);
    });
  }, [token, refreshData]);

  const loadRestaurants = useCallback(
    async (cityOverride?: string, queryOverride?: string) => {
      const q = (queryOverride ?? topSearch).trim();
      const city = cityOverride !== undefined ? cityOverride : filterCity;
      setLoadingRestaurants(true);
      try {
        const res = await api.searchRestaurants({
          city: city || undefined,
          cuisine: filterCuisine || undefined,
          query: q || undefined,
          diet: user?.profile.diet,
          exclude_allergens: user?.profile.allergens.join(",") || undefined,
          max_price: filterMaxPrice ? Number(filterMaxPrice) : undefined,
          limit: 40,
        });
        setRestaurants(res.restaurants);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load restaurants");
      } finally {
        setLoadingRestaurants(false);
      }
    },
    [user, filterCity, filterCuisine, filterMaxPrice, topSearch]
  );

  useEffect(() => {
    if (tab === "home") {
      loadRestaurants();
    }
  }, [tab, loadRestaurants]);

  // Live auto-refresh for active order tracking (PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED)
  useEffect(() => {
    if (!token || !activeOrder) return;
    if (activeOrder.status === "DELIVERED" || activeOrder.status === "CANCELLED") return;

    const timer = window.setInterval(async () => {
      try {
        const latest = await api.trackOrder(token, activeOrder.id);
        setActiveOrder(latest);
        setOrders((prev) => prev.map((o) => (o.id === latest.id ? latest : o)));
      } catch {
        // Ignore transient network hiccups while polling
      }
    }, 3000);

    return () => window.clearInterval(timer);
  }, [token, activeOrder?.id, activeOrder?.status]);

  // Auto-scroll chat box to the latest message whenever messages update or busy state changes
  useEffect(() => {
    if (tab === "chat") {
      chatEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [tab, messages, busy]);

  // Auto-delete chat history whenever user leaves the chat box (back button, logo, Orders, search, swipe)
  useEffect(() => {
    if (prevTabRef.current === "chat" && tab !== "chat") {
      stopSpeaking();
      setSpeakingMsgId(null);
      setMessages([]);
      setConversationId(null);
      setInput("");
      setPreview(null);
    }
    prevTabRef.current = tab;
  }, [tab]);

  // Close candidate profile dropdown when clicking anywhere outside or pressing Escape
  useEffect(() => {
    if (!profileMenuOpen) return;
    const handleOutsideClick = (e: MouseEvent) => {
      if (profileMenuRef.current && !profileMenuRef.current.contains(e.target as Node)) {
        setProfileMenuOpen(false);
      }
    };
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key === "Escape") setProfileMenuOpen(false);
    };
    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("keydown", handleEscape);
    };
  }, [profileMenuOpen]);

  const handleAuthenticated = (tok: string, authUser?: UserMe) => {
    localStorage.setItem("twiggy_token", tok);
    setToken(tok);
    if (authUser) {
      setUser(authUser);
      setFilterCity(authUser.profile.city);
      setProfCity(authUser.profile.city);
      setProfAddress(authUser.profile.address || "");
      setProfDiet(authUser.profile.diet);
      setProfAllergens(authUser.profile.allergens);
      setProfBudget(authUser.profile.default_budget ? String(authUser.profile.default_budget) : "");
    }
    setMessages([]);
    setConversationId(null);
    setPreview(null);
    setError(null);
    setTab("home");
  };

  const handleLogout = async () => {
    await api.logout().catch(() => {});
    localStorage.removeItem("twiggy_token");
    setToken(null);
    setUser(null);
    setCart(null);
    setPreview(null);
    setOrders([]);
    setActiveOrder(null);
    setMessages([]);
    setConversationId(null);
    setProfileMenuOpen(false);
    setTab("home");
  };

  const handleSendChat = async (textOverride?: string) => {
    const text = (textOverride ?? input).trim();
    if (!text || !token) return;
    setInput("");
    setError(null);

    // If user just added a dish and types any natural confirmation ("yes", "yes place order", "confirm", "haan kar do", etc.)
    const lastMsg = messages[messages.length - 1];
    const isDirectConfirm =
      /\b(yes|yep|yeah|confirm|confirmed|conferm|conform|place\s+order|order\s+place|order\s+kar\s+do|kar\s+do|proceed|haan|ha|ok|okay|done|sure)\b/i.test(
        text
      ) && !/\b(no|not|cancel|stop|don't|dont|nahi|mat|edit|remove|change|later)\b/i.test(text);
    if (lastMsg?.addedCartSummary && isDirectConfirm) {
      setMessages((prev) => [...prev, { id: `u-${Date.now()}`, role: "user", text }]);
      await handleConfirmDirectFromCart();
      return;
    }

    setBusy(true);
    setMessages((prev) => [...prev, { id: `u-${Date.now()}`, role: "user", text }]);
    try {
      const res = await api.sendChat(token, text, conversationId);
      setConversationId(res.conversation_id);
      const showCards =
        res.intent === "search_food" || res.intent === "discover" || res.intent === "swap_item";
      const isPreview = res.intent === "preview_order" && res.cart_summary && "items" in res.cart_summary;
      const isCartAdded =
        (res.intent === "add_to_cart" || res.intent === "update_qty") &&
        res.cart_summary &&
        "items" in res.cart_summary &&
        (res.cart_summary as CartResponse).items.length > 0;
      const msgId = `a-${Date.now()}`;
      setMessages((prev) => [
        ...prev,
        {
          id: msgId,
          role: "assistant",
          text: res.reply,
          intent: res.intent,
          language: res.language || "en",
          restaurants: showCards ? res.candidate_restaurants : [],
          dishes: showCards ? res.candidate_dishes : [],
          previewSummary: isPreview ? (res.cart_summary as OrderPreviewResponse) : null,
          addedCartSummary: isCartAdded ? (res.cart_summary as CartResponse) : null,
          approvalState: res.approval_state,
          toolTrace: res.tool_trace,
        },
      ]);
      // Auto-speak short summary (never reads out food item names/lists) when user used voice input
      if (lastInputWasVoiceRef.current && token) {
        lastInputWasVoiceRef.current = false;
        setSpeakingMsgId(msgId);
        const spoken = buildSpokenSummary(res.intent, res.reply, res.language || "en");
        speakGenieReply(token, spoken, res.language || "en", () => setSpeakingMsgId(null));
      } else {
        lastInputWasVoiceRef.current = false;
      }
      // Avoid redundant /api/cart round-trip when chat already returned updated cart items
      if (
        res.cart_summary &&
        "items" in res.cart_summary &&
        res.intent !== "preview_order"
      ) {
        setCart(res.cart_summary as CartResponse);
      } else if (res.intent === "add_to_cart" || res.intent === "update_qty" || res.intent === "remove_item" || res.approval_state === "placed") {
        const freshCart = await api.getCart(token);
        setCart(freshCart);
      }
      if (res.approval_state === "placed" && res.last_order_id) {
        const freshOrders = await api.listOrders(token);
        setOrders(freshOrders);
        setActiveOrder(freshOrders[0] || null);
        setPreview(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Chat failed");
    } finally {
      setBusy(false);
    }
  };

  const handleAddToCart = async (dishId: string) => {
    if (!token) return;
    setBusy(true);
    setError(null);
    setPreview(null);
    try {
      const updated = await api.addToCart(token, dishId, 1);
      setCart(updated);
      const addedItem = updated.items.find((i) => i.dish_id === dishId);
      const dishLabel = addedItem ? addedItem.dish_name : dishId;
      // Show Added-to-Cart confirmation card directly in the chat workspace
      setMessages((prev) => [
        ...prev,
        {
          id: `ac-${Date.now()}`,
          role: "assistant",
          intent: "add_to_cart",
          text: `Added ${dishLabel} to your cart. Do you want to confirm and place this order?`,
          addedCartSummary: updated,
          toolTrace: [
            { tool: "add_to_cart", status: "completed", duration_ms: 0, summary: "Added to cart" },
          ],
        },
      ]);
      setTab("chat");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add dish");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmDirectFromCart = async () => {
    if (!token) return;
    setBusy(true);
    setError(null);
    try {
      const prev = await api.previewOrder(token);
      if (prev.requires_high_value_approval) {
        // High-value (>₹2,000) MUST still show secondary approval receipt card
        setPreview(prev);
        setMessages((m) => [
          ...m,
          {
            id: `hv-${Date.now()}`,
            role: "assistant",
            intent: "preview_order",
            text: prev.approval_message,
            previewSummary: prev,
            approvalState: "awaiting_high_value",
          },
        ]);
        return;
      }
      const order = await api.placeOrder(token, prev.confirmation_id, false);
      setPreview(null);
      setActiveOrder(order);
      setOrders((o) => [order, ...o]);
      setCart(await api.getCart(token));
      setMessages((m) => [
        ...m,
        {
          id: `ord-${Date.now()}`,
          role: "assistant",
          intent: "confirm_order",
          text: `Order placed successfully!\nOrder ID: ${order.id}\nStatus: ${order.status} · Total Paid: ₹${order.total.toFixed(2)}`,
          toolTrace: [
            { tool: "preview_order", status: "completed", duration_ms: 0, summary: "Validated" },
            { tool: "place_order", status: "completed", duration_ms: 0, summary: "Placed" },
          ],
        },
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Order placement failed");
    } finally {
      setBusy(false);
    }
  };

  const handleUpdateQty = async (itemId: string, qty: number) => {
    if (!token) return;
    setBusy(true);
    setError(null);
    setPreview(null);
    try {
      setCart(await api.updateCartItem(token, itemId, qty));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update quantity");
    } finally {
      setBusy(false);
    }
  };

  const handleRemoveItem = async (itemId: string) => {
    if (!token) return;
    setBusy(true);
    setError(null);
    setPreview(null);
    try {
      setCart(await api.removeCartItem(token, itemId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not remove item");
    } finally {
      setBusy(false);
    }
  };

  const handlePreviewCheckout = async () => {
    if (!token) return;
    setBusy(true);
    setError(null);
    try {
      setPreview(await api.previewOrder(token));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Preview failed");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmOrder = async (highValueConfirmed: boolean) => {
    if (!token || !preview) return;
    setBusy(true);
    setError(null);
    try {
      const order = await api.placeOrder(token, preview.confirmation_id, highValueConfirmed);
      setPreview(null);
      setActiveOrder(order);
      setOrders((prev) => [order, ...prev]);
      setCart(await api.getCart(token));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Order placement failed");
    } finally {
      setBusy(false);
    }
  };

  const handleCancelOrder = async (orderId: string) => {
    if (!token) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await api.cancelOrder(token, orderId, "Cancelled from dashboard");
      setOrders((prev) => prev.map((o) => (o.id === orderId ? updated : o)));
      if (activeOrder?.id === orderId) setActiveOrder(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not cancel order");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setBusy(true);
    setError(null);
    setProfSaved(false);
    try {
      const updated = await api.updateProfile(token, {
        address: profAddress || null,
        city: profCity,
        diet: profDiet,
        allergens: profAllergens,
        default_budget: profBudget ? Number(profBudget) : null,
      });
      setUser((prev) => (prev ? { ...prev, profile: updated } : prev));
      setFilterCity(updated.city);
      setProfSaved(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save profile");
    } finally {
      setBusy(false);
    }
  };

  const handleOpenMenu = async (restaurantId: string) => {
    setBusy(true);
    setError(null);
    try {
      const menu = await api.getMenu(restaurantId);
      setSelectedMenu(menu);
      setTab("home");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load menu");
    } finally {
      setBusy(false);
    }
  };

  if (!token || !user) {
    return <AuthScreen onAuthenticated={handleAuthenticated} />;
  }

  const handleTopSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setSelectedMenu(null);
    setTab("home");
    loadRestaurants(filterCity, topSearch);
  };

  const handleCityChange = async (newCity: string) => {
    setFilterCity(newCity);
    setProfCity(newCity);
    if (token) {
      try {
        const updated = await api.updateProfile(token, { city: newCity });
        setUser((prev) => (prev ? { ...prev, profile: updated } : prev));
      } catch {
        // non-blocking
      }
    }
    if (tab === "home") {
      loadRestaurants(newCity, topSearch);
    }
  };

  return (
    <div className="app-shell">
      {/* Zomato-Style Top Header (No Sidebar) */}
      <header className="z-header">
        <div className="z-header-inner">
          <button
            type="button"
            className="z-brand"
            onClick={() => {
              setSelectedMenu(null);
              setTab("home");
            }}
          >
            <span className="z-brand-word">twiggy</span>
            <span className="z-brand-tag">genie</span>
          </button>

          {/* Unified Location | Search Bar */}
          <form className="z-search-bar" onSubmit={handleTopSearchSubmit}>
            <div className="z-location-wrap">
              <span className="z-pin" aria-hidden="true">📍</span>
              <select
                className="z-location-select"
                value={filterCity || user.profile.city}
                onChange={(e) => handleCityChange(e.target.value)}
                title={user.profile.address || user.profile.city}
              >
                {CITIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                    {user.profile.city === c && user.profile.address
                      ? ` · ${user.profile.address}`
                      : ""}
                  </option>
                ))}
              </select>
            </div>

            <span className="z-divider" />

            <div className="z-query-wrap">
              <span className="z-query-icon" aria-hidden="true">🔍</span>
              <input
                className="z-query-input"
                value={topSearch}
                onChange={(e) => setTopSearch(e.target.value)}
                placeholder="Search for restaurant, cuisine or a dish"
              />
            </div>
          </form>

          <div className="z-header-actions">
            {/* Genie Chat / Back to Home toggle inside z-header-inner */}
            <button
              type="button"
              className={`z-genie-btn ${tab === "chat" ? "active" : ""}`}
              onClick={() => {
                setSelectedMenu(null);
                setTab(tab === "chat" ? "home" : "chat");
              }}
            >
              {tab === "chat" ? "← Back to Home" : "💬 Genie Chat"}
            </button>

            {/* My Orders button positioned between Genie Chat and Candidate Profile */}
            <button
              type="button"
              className={`z-orders-btn ${tab === "orders" ? "active" : ""}`}
              onClick={() => {
                setSelectedMenu(null);
                setProfileMenuOpen(false);
                setTab(tab === "orders" ? "home" : "orders");
              }}
            >
              📦 My Orders
              {orders.length > 0 && <span className="z-orders-count">{orders.length}</span>}
            </button>

            {/* Logged-in Candidate Details (in Zomato "Log in" position) */}
            <div className="z-profile-anchor" ref={profileMenuRef}>
              <button
                type="button"
                className="z-user-btn"
                onClick={() => setProfileMenuOpen((v) => !v)}
              >
                <span className="z-avatar">{(user.name || "U").charAt(0).toUpperCase()}</span>
                <span className="z-user-text">
                  <div className="z-user-name">{user.name}</div>
                </span>
              </button>

              {profileMenuOpen && (
                <div className="z-profile-menu">
                  <div className="z-pm-head">
                    <span className="z-avatar">{(user.name || "U").charAt(0).toUpperCase()}</span>
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontWeight: 700, fontSize: 14 }}>{user.name}</div>
                      <div className="meta-text" style={{ wordBreak: "break-all" }}>
                        {user.email}
                      </div>
                    </div>
                  </div>
                  <div className="z-pm-actions">
                    <button
                      type="button"
                      className="z-pm-item"
                      onClick={() => {
                        setProfAddress(user.profile.address || "");
                        setProfCity(user.profile.city);
                        setProfDiet(user.profile.diet);
                        setProfBudget(user.profile.default_budget ? String(user.profile.default_budget) : "");
                        setProfAllergens(user.profile.allergens);
                        setProfSaved(false);
                        setSelectedMenu(null);
                        setProfileMenuOpen(false);
                        setTab("profile");
                      }}
                    >
                      <span>👤</span>
                      <span>Profile</span>
                    </button>
                    <button
                      type="button"
                      className="z-pm-item"
                      onClick={() => {
                        setSelectedMenu(null);
                        setProfileMenuOpen(false);
                        setTab("tokens");
                      }}
                    >
                      <span>🔑</span>
                      <span>API Tokens</span>
                    </button>
                    <div className="z-pm-divider" />
                    <button
                      type="button"
                      className="z-pm-item z-pm-item-danger"
                      onClick={() => {
                        setProfileMenuOpen(false);
                        handleLogout();
                      }}
                    >
                      <span>↪</span>
                      <span>Logout</span>
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </header>

      {/* 2-Column Workspace + Sticky Cart/Tracker */}
      <div className="body-grid">
        {/* Main Workspace (supports swipe/slide right to go back to Home) */}
        <main
          className="main-col"
          onTouchStart={handleTouchStart}
          onTouchMove={handleTouchMove}
          onTouchEnd={handleTouchEnd}
          onWheel={handleWheelBack}
          style={
            dragOffsetX > 0
              ? {
                  transform: `translateX(${dragOffsetX}px)`,
                  opacity: Math.max(0.65, 1 - dragOffsetX / 420),
                  transition: isDragging ? "none" : "transform 0.22s ease, opacity 0.22s ease",
                }
              : { transition: "transform 0.22s ease, opacity 0.22s ease" }
          }
        >
          <div className="workspace-scroll">
          {error && <div className="error-banner">{error}</div>}

          {/* CHAT TAB */}
          {tab === "chat" && (
            <>
              <div className="welcome-card">
                <h2>Hello {user.name.split(" ")[0]}!</h2>
                <p>What would you like to order today? Genie checks open status, diet, allergens, and ETA automatically.</p>
                <div className="chip-row">
                  {SUGGESTED_PROMPTS.map((p) => (
                    <button key={p} className="prompt-chip" onClick={() => handleSendChat(p)}>
                      {p}
                    </button>
                  ))}
                </div>
              </div>

              {messages.map((m) => (
                <React.Fragment key={m.id}>
                  {/* Friendly status indicator separate from Genie's conversational reply */}
                  {m.role === "assistant" && !m.addedCartSummary && m.toolTrace && m.toolTrace.length > 0 && (
                    <div className="trace-bar" style={{ alignSelf: "flex-start", marginTop: 0 }}>
                      {m.toolTrace.map((tr, i) => (
                        <span key={i} className={`trace-pill ${tr.status}`}>
                          {tr.status === "completed" ? "✓" : tr.status === "failed" ? "✕" : "…"}{" "}
                          {friendlyToolLabel(tr.tool, tr.status)}
                        </span>
                      ))}
                    </div>
                  )}

                  {m.previewSummary ? (
                    <div className="order-preview-card">
                      <div className="op-header">
                        <div>
                          <div className="op-rest-name">{m.previewSummary.restaurant_name}</div>
                          <div className="meta-text">Order Preview · Verify before placing</div>
                        </div>
                        <span className="op-eta-badge">
                          ~{m.previewSummary.estimated_eta_minutes} min
                        </span>
                      </div>

                      <div className="op-section">
                        <div className="op-section-title">Items</div>
                        {m.previewSummary.items.map((item) => (
                          <div key={item.id || item.dish_id} className="op-item-row">
                            <div className="op-item-left">
                              <span
                                className={`veg-dot ${item.veg_type === "nonveg" ? "nonveg" : ""}`}
                              />
                              <span style={{ fontWeight: 600 }}>
                                {item.quantity}× {item.dish_name}
                              </span>
                            </div>
                            <span style={{ fontWeight: 700 }}>₹{item.line_total.toFixed(0)}</span>
                          </div>
                        ))}
                      </div>

                      <div className="op-section" style={{ borderBottom: "none" }}>
                        <div className="op-section-title">Bill Details</div>
                        <div className="op-bill-row">
                          <span>Item Total</span>
                          <span>₹{m.previewSummary.subtotal.toFixed(2)}</span>
                        </div>
                        <div className="op-bill-row">
                          <span>Delivery Fee</span>
                          <span>₹{m.previewSummary.delivery_fee.toFixed(2)}</span>
                        </div>
                        <div className="op-bill-row">
                          <span>GST & Restaurant Charges (5%)</span>
                          <span>₹{m.previewSummary.taxes.toFixed(2)}</span>
                        </div>
                        <div className="op-bill-row total">
                          <span>TO PAY</span>
                          <span>₹{m.previewSummary.total.toFixed(2)}</span>
                        </div>
                      </div>

                      {m.previewSummary.requires_high_value_approval && (
                        <div className="op-hv-banner">
                          High-value order (&gt;₹2,000): Explicit secondary confirmation required.
                        </div>
                      )}

                      <div className="op-footer">
                        <button
                          className="btn-success"
                          style={{ flex: 1 }}
                          disabled={busy}
                          onClick={() =>
                            handleSendChat(
                              m.previewSummary?.requires_high_value_approval
                                ? "confirm high value order"
                                : "yes, place order"
                            )
                          }
                        >
                          {m.previewSummary.requires_high_value_approval
                            ? "Confirm High-Value Order"
                            : "Yes, Place Order"}
                        </button>
                        <button
                          className="btn-outline"
                          disabled={busy}
                          onClick={() => setPreview(null)}
                        >
                          Edit Cart
                        </button>
                      </div>
                    </div>
                  ) : m.addedCartSummary ? (
                    (() => {
                      const addedDish =
                        m.addedCartSummary.items[m.addedCartSummary.items.length - 1];
                      const restName =
                        m.addedCartSummary.restaurant_name || addedDish?.restaurant_name || "";
                      return (
                        <div className="added-cart-card" style={{ maxWidth: 460 }}>
                          <div className="ac-header">
                            <span>✓ Successfully Added to Cart</span>
                            <span
                              style={{
                                background: "#dcfce7",
                                color: "#15803d",
                                fontSize: 11,
                                fontWeight: 700,
                                padding: "3px 10px",
                                borderRadius: 999,
                              }}
                            >
                              Success
                            </span>
                          </div>
                          <div className="ac-body" style={{ gap: 11 }}>
                            <div>
                              <div style={{ fontWeight: 800, fontSize: 14, marginBottom: 4, color: "var(--text)" }}>
                                Genie
                              </div>
                              <div style={{ fontSize: 13.5, color: "var(--text-secondary)", lineHeight: 1.45 }}>
                                Great choice! I&apos;ve added{" "}
                                <strong>
                                  {addedDish.dish_name} × {addedDish.quantity}
                                </strong>{" "}
                                {restName && (
                                  <>
                                    from <strong>{restName}</strong>{" "}
                                  </>
                                )}
                                to your cart.
                              </div>
                            </div>

                            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                              <img
                                src={getDishImage(addedDish.dish_name, "")}
                                alt={addedDish.dish_name}
                                style={{
                                  width: 56,
                                  height: 56,
                                  borderRadius: 12,
                                  objectFit: "cover",
                                  border: "1px solid var(--border)",
                                  flexShrink: 0,
                                }}
                              />
                              <div style={{ minWidth: 0, flex: 1 }}>
                                <div style={{ fontWeight: 700, fontSize: 13.5, color: "var(--text)" }}>
                                  {addedDish.dish_name} × {addedDish.quantity}
                                </div>
                                <div
                                  className="tabular"
                                  style={{ fontWeight: 800, fontSize: 15, color: "var(--text)", marginTop: 2 }}
                                >
                                  ₹{addedDish.line_total.toFixed(0)}
                                </div>
                              </div>
                            </div>

                            <div style={{ fontSize: 13, color: "var(--text-secondary)" }}>
                              Would you like to add more items or proceed to checkout?
                            </div>
                          </div>
                          <div className="ac-footer" style={{ gap: 10 }}>
                            <button
                              className="btn-outline"
                              style={{ flex: 1, border: "none", background: "transparent", fontWeight: 700 }}
                              disabled={busy}
                              onClick={() => {
                                setTab("home");
                                if (m.addedCartSummary?.restaurant_id) {
                                  handleOpenMenu(m.addedCartSummary.restaurant_id);
                                }
                              }}
                            >
                              Add More Items
                            </button>
                            <button
                              className="btn-add-dish"
                              style={{ flex: 1, padding: "9px 14px", fontSize: 13 }}
                              disabled={busy}
                              onClick={() => handleSendChat("Order Place")}
                            >
                              Proceed to Checkout
                            </button>
                          </div>
                        </div>
                      );
                    })()
                  ) : (
                    <div className={`msg ${m.role === "user" ? "msg-user" : "msg-assistant"}`}>
                      {m.role === "assistant" && (
                        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 4 }}>
                          <span style={{ fontWeight: 800, fontSize: 12.5, color: "var(--primary)" }}>
                            Genie
                          </span>
                          <button
                            type="button"
                            className="msg-speak-btn"
                            title={speakingMsgId === m.id ? "Stop audio" : "Listen"}
                            onClick={() => {
                              if (speakingMsgId === m.id) {
                                stopSpeaking();
                                setSpeakingMsgId(null);
                              } else if (token) {
                                setSpeakingMsgId(m.id);
                                const spoken = buildSpokenSummary(m.intent || null, m.text, m.language || "en");
                                speakGenieReply(token, spoken, m.language || "en", () =>
                                  setSpeakingMsgId(null)
                                );
                              }
                            }}
                          >
                            {speakingMsgId === m.id ? "⏹ Stop" : "🔊 Listen"}
                          </button>
                        </div>
                      )}
                      <div>{m.text}</div>
                    </div>
                  )}

                  {(m.intent === "search_food" || m.intent === "discover" || m.intent === "swap_item") && m.restaurants && m.restaurants.length > 0 && (
                    <div className="card-grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(256px, 1fr))" }}>
                      {m.restaurants.slice(0, 3).map((r, rIdx) => {
                        const ct = cuisineTheme(r.cuisine);
                        return (
                          <div key={r.id} className="rest-card">
                            <div className="rest-photo-wrap" style={{ height: 118 }}>
                              <img className="rest-photo" src={ct.image} alt={ct.label} loading="lazy" />
                              <div className="rest-photo-scrim" />
                              <span className="rest-photo-cuisine">
                                <span aria-hidden="true">📍</span>
                                {ct.label}
                              </span>
                              <span className="rest-photo-eta">
                                <span aria-hidden="true">🕒</span>
                                {r.estimated_eta_minutes ?? "—"} min
                              </span>
                            </div>
                            <div className="rest-card-body">
                              <div className="card-title-row">
                                <span className="rest-name-wrap">
                                  <span className="card-title">{r.name}</span>
                                  {r.is_open && (
                                    <span className="verified-badge" title="Verified Open Restaurant">
                                      ✓
                                    </span>
                                  )}
                                </span>
                                <span className="badge badge-rating">★ {r.rating.toFixed(1)}</span>
                              </div>
                              <div className="rest-meta-row">
                                {rIdx === 0 && <span className="top-pick-tag">TOP PICK</span>}
                                <span>🕒 {r.open_hours}</span>
                              </div>
                              {r.matching_dishes.slice(0, 2).map((d) => (
                                <div key={d.id} className="dish-mini">
                                  <div style={{ minWidth: 0 }}>
                                    <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 600, fontSize: 12.5 }}>
                                      <span className={`veg-dot ${d.veg_type === "nonveg" ? "nonveg" : ""}`} />
                                      <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                                        {d.name}
                                      </span>
                                    </div>
                                    <div className="meta-text tabular" style={{ marginTop: 2 }}>
                                      ₹{d.price.toFixed(0)}
                                      {d.jain_friendly ? " • Jain" : ""}
                                      {d.spice_level !== undefined ? ` • Spice ${d.spice_level}/5` : ""}
                                    </div>
                                  </div>
                                  <button
                                    className="btn-add-dish"
                                    disabled={busy}
                                    onClick={() => handleAddToCart(d.id)}
                                  >
                                    ADD
                                  </button>
                                </div>
                              ))}
                              <button className="btn-view-menu" onClick={() => handleOpenMenu(r.id)}>
                                View Menu →
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </React.Fragment>
              ))}
              <div ref={chatEndRef} />
            </>
          )}

          {/* HOME TAB (All Restaurants + Menu View) */}
          {tab === "home" && (
            <>
              {selectedMenu ? (
                <>
                  <div className="card-title-row">
                    <button className="btn-outline" onClick={() => setSelectedMenu(null)}>
                      ← Back to Restaurants
                    </button>
                    {!selectedMenu.orderable && (
                      <span className="badge badge-closed">Closed — Not Orderable</span>
                    )}
                  </div>
                  <div className="card">
                    <div className="card-title-row">
                      <span className="card-title">{selectedMenu.restaurant.name}</span>
                      <span className="badge badge-rating">★ {selectedMenu.restaurant.rating}</span>
                    </div>
                    <div className="meta-text">
                      {selectedMenu.restaurant.cuisine} • {selectedMenu.restaurant.city} •{" "}
                      {selectedMenu.restaurant.open_hours}
                    </div>
                    <div className="meta-text" style={{ fontStyle: "italic" }}>
                      Untrusted description: {selectedMenu.restaurant.untrusted_description}
                    </div>
                  </div>
                  <div className="card-grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(248px, 1fr))" }}>
                    {selectedMenu.dishes.map((d) => (
                      <div key={d.id} className="dish-card">
                        <div className="dish-photo-wrap">
                          <img
                            className="dish-photo"
                            src={getDishImage(d.name, selectedMenu.restaurant.cuisine)}
                            alt={d.name}
                            loading="lazy"
                          />
                          <span className="dish-photo-price tabular">₹{d.price.toFixed(0)}</span>
                          <span className="dish-photo-rating">★ {d.rating.toFixed(1)}</span>
                        </div>
                        <div className="dish-card-body">
                          <div className="dish-title-row">
                            <span className={`veg-dot ${d.veg_type === "nonveg" ? "nonveg" : ""}`} />
                            <span className="dish-title">{d.name}</span>
                          </div>
                          <div className="rest-tag-row">
                            <span className={`rest-tag ${d.veg_type === "nonveg" ? "badge-nonveg" : "rest-tag-veg"}`}>
                              {d.veg_type}
                            </span>
                            {d.jain_friendly && <span className="rest-tag rest-tag-jain">Jain Friendly</span>}
                            <span className="rest-tag rest-tag-spice">Spice {d.spice_level}/5</span>
                          </div>
                          <div className="meta-text">
                            Allergens: {d.allergens.length > 0 ? d.allergens.join(", ") : "none declared"}
                          </div>
                          <div className="dish-card-footer">
                            <span className="meta-text" style={{ fontWeight: 600 }}>
                              🕒 ~{d.eta_minutes} min
                            </span>
                            <button
                              className="btn-add-dish"
                              disabled={busy || !d.orderable}
                              onClick={() => handleAddToCart(d.id)}
                            >
                              {d.orderable ? "ADD +" : "Closed"}
                            </button>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </>
              ) : (
                <>
                  <section className="food-carousel-section">
                    <div className="food-carousel-head">
                      <h2 className="food-carousel-title">Order our best food options</h2>
                      <div className="food-carousel-arrows">
                        {selectedFoodQuery && (
                          <button
                            type="button"
                            className="btn-outline"
                            style={{ padding: "5px 10px", fontSize: 12 }}
                            onClick={() => {
                              setSelectedFoodQuery("");
                              setTopSearch("");
                              loadRestaurants(filterCity, "");
                            }}
                          >
                            Clear
                          </button>
                        )}
                        <button
                          type="button"
                          className="carousel-arrow-btn"
                          aria-label="Scroll left"
                          onClick={() => carouselRef.current?.scrollBy({ left: -340, behavior: "smooth" })}
                        >
                          ←
                        </button>
                        <button
                          type="button"
                          className="carousel-arrow-btn"
                          aria-label="Scroll right"
                          onClick={() => carouselRef.current?.scrollBy({ left: 340, behavior: "smooth" })}
                        >
                          →
                        </button>
                      </div>
                    </div>

                    <div className="food-carousel-track" ref={carouselRef}>
                      {FOOD_OPTIONS.map((opt) => {
                        const isActive = selectedFoodQuery === opt.query;
                        return (
                          <button
                            type="button"
                            key={opt.label}
                            className={`food-option-tile ${isActive ? "active" : ""}`}
                            onClick={() => {
                              const nextQuery = isActive ? "" : opt.query;
                              setSelectedFoodQuery(nextQuery);
                              setTopSearch(nextQuery);
                              loadRestaurants(filterCity, nextQuery);
                            }}
                          >
                            <span className="food-option-img-wrap">
                              <img
                                className="food-option-img"
                                src={opt.image}
                                alt={opt.label}
                                loading="lazy"
                              />
                            </span>
                            <span className="food-option-label">{opt.label}</span>
                          </button>
                        );
                      })}
                    </div>
                  </section>
                  {loadingRestaurants ? (
                    <div className="panel-box" style={{ textAlign: "center", padding: 32 }}>
                      <div className="meta-text" style={{ fontSize: 14 }}>
                        Loading restaurants in {filterCity || "all cities"}…
                      </div>
                    </div>
                  ) : restaurants.length === 0 ? (
                    <div className="panel-box" style={{ textAlign: "center", padding: 32, alignItems: "center" }}>
                      <div style={{ fontWeight: 700, fontSize: 15 }}>No matching restaurants found</div>
                      <div className="meta-text">
                        Try clearing your search or choosing another city.
                      </div>
                      <button
                        className="btn-outline"
                        onClick={() => {
                          setTopSearch("");
                          setFilterCuisine("");
                          setFilterMaxPrice("");
                          setFilterCity("");
                          loadRestaurants("", "");
                        }}
                      >
                        Show All Restaurants
                      </button>
                    </div>
                  ) : (
                    <div className="card-grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(268px, 1fr))" }}>
                    {restaurants.map((r) => {
                      const ct = cuisineTheme(r.cuisine);
                      const tags = getRestaurantTags(r);
                      return (
                        <div key={r.id} className="rest-card">
                          <div className="rest-photo-wrap">
                            <img className="rest-photo" src={ct.image} alt={ct.label} loading="lazy" />
                            <div className="rest-photo-scrim" />
                            <span className="rest-photo-cuisine">
                              <span aria-hidden="true">📍</span>
                              {ct.label}
                            </span>
                            <span className="rest-photo-eta">
                              <span aria-hidden="true">🕒</span>
                              {r.estimated_eta_minutes ?? "—"} min
                            </span>
                          </div>

                          <div className="rest-card-body">
                            <div className="card-title-row">
                              <span className="rest-name-wrap">
                                <span className="card-title" style={{ fontSize: 16 }}>
                                  {r.name}
                                </span>
                                {r.is_open && (
                                  <span className="verified-badge" title="Verified Open Restaurant">
                                    ✓
                                  </span>
                                )}
                              </span>
                              <span className="badge badge-rating">★ {r.rating.toFixed(1)}</span>
                            </div>

                            <div className="rest-meta-row">
                              <span>📍 {r.city}</span>
                              <span>•</span>
                              <span>🕒 {r.open_hours}</span>
                            </div>

                            <div className="rest-tag-row">
                              {tags.hasVeg && <span className="rest-tag rest-tag-veg">Veg</span>}
                              {tags.hasJain && <span className="rest-tag rest-tag-jain">Jain Friendly</span>}
                              {tags.spiceLabel && (
                                <span className="rest-tag rest-tag-spice">{tags.spiceLabel}</span>
                              )}
                            </div>

                            <button className="btn-view-menu" onClick={() => handleOpenMenu(r.id)}>
                              View Menu →
                            </button>
                          </div>
                        </div>
                      );
                    })}
                    </div>
                  )}
                </>
              )}
            </>
          )}

          {/* ORDERS TAB */}
          {tab === "orders" && (
            <>
              {orders.length === 0 ? (
                <div className="card">
                  <div className="meta-text">No orders placed yet.</div>
                </div>
              ) : (
                orders.map((o) => (
                  <div key={o.id} className="card">
                    <div className="card-title-row">
                      <span className="card-title">Order {o.id.slice(0, 8)}…</span>
                      <span className="badge badge-jain">{o.status}</span>
                    </div>
                    <div className="meta-text">
                      {new Date(o.created_at).toLocaleString()} • Total: ₹{o.total.toFixed(2)}
                    </div>
                    <div className="meta-text">
                      {o.items.map((i) => `${i.quantity}× ${i.dish_name_snapshot}`).join(", ")}
                    </div>
                    <div className="approval-actions">
                      <button className="btn-outline" onClick={() => setActiveOrder(o)}>
                        Track in Sidebar
                      </button>
                      {(o.status === "PLACED" || o.status === "ACCEPTED") && (
                        <button className="btn-danger-outline" onClick={() => handleCancelOrder(o.id)}>
                          Cancel Order
                        </button>
                      )}
                    </div>
                  </div>
                ))
              )}
            </>
          )}

          {/* PROFILE TAB */}
          {tab === "profile" && (
            <form className="card" onSubmit={handleSaveProfile} style={{ maxWidth: 560 }}>
              <div className="card-title">Candidate Details & Delivery Address</div>
              <div className="meta-text" style={{ lineHeight: 1.55 }}>
                <strong>Name:</strong> {user.name} · <strong>Email:</strong> {user.email}
              </div>
              {profSaved && (
                <div className="badge badge-jain" style={{ padding: "8px 12px" }}>
                  ✓ Profile & delivery address saved to Neon PostgreSQL
                </div>
              )}
              <div className="field">
                <label>Delivery Address</label>
                <input
                  value={profAddress}
                  onChange={(e) => setProfAddress(e.target.value)}
                  placeholder="House/Flat, Street, Area, Landmark"
                />
              </div>
              <div className="form-grid">
                <div className="field">
                  <label>City</label>
                  <select value={profCity} onChange={(e) => setProfCity(e.target.value)}>
                    {CITIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label>Diet</label>
                  <select value={profDiet} onChange={(e) => setProfDiet(e.target.value as DietType)}>
                    <option value="veg">Vegetarian</option>
                    <option value="jain">Jain (strict)</option>
                    <option value="eggetarian">Eggetarian</option>
                    <option value="nonveg">Non-Veg</option>
                  </select>
                </div>
              </div>
              <div className="field">
                <label>Default Budget (₹)</label>
                <input
                  type="number"
                  min={100}
                  value={profBudget}
                  onChange={(e) => setProfBudget(e.target.value)}
                />
              </div>
              <div className="field">
                <label>Excluded Allergens</label>
                <div className="chip-row">
                  {ALLERGENS.map((a) => {
                    const active = profAllergens.includes(a);
                    return (
                      <button
                        type="button"
                        key={a}
                        className="prompt-chip"
                        style={
                          active
                            ? { background: "var(--primary)", color: "#fff", borderColor: "var(--primary)" }
                            : undefined
                        }
                        onClick={() =>
                          setProfAllergens((prev) =>
                            prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]
                          )
                        }
                      >
                        {active ? `✕ ${a}` : a}
                      </button>
                    );
                  })}
                </div>
              </div>
              <button className="btn-primary" type="submit" disabled={busy}>
                Save Preferences
              </button>
            </form>
          )}

          {/* MCP & API BEARER TOKENS TAB */}
          {tab === "tokens" && <ApiTokensPage token={token} />}
        </div>

        {tab === "chat" && (
          <>
            {voiceState === "listening" && (
              <div className="voice-status-strip">
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  <div className="voice-wave">
                    <span /><span /><span /><span /><span />
                  </div>
                  <span>Listening… Click the mic button again when you finish speaking</span>
                </div>
              </div>
            )}
            {voiceState === "processing" && (
              <div className="voice-status-strip">
                <span>⏳ Converting speech to text…</span>
              </div>
            )}
            {voiceState === "completed" && (
              <div className="voice-status-strip done">
                <span>
                  ✓ Text ready{detectedLang ? ` (${detectedLang})` : ""} — review or edit below before sending
                </span>
              </div>
            )}
            {voiceError && (
              <div className="voice-status-strip error">
                <span>{voiceError}</span>
                <button type="button" className="btn-outline" style={{ padding: "3px 9px", fontSize: 11 }} onClick={clearVoiceError}>
                  Dismiss
                </button>
              </div>
            )}

            <form
              className="composer"
              onSubmit={(e) => {
                e.preventDefault();
                handleSendChat();
              }}
            >
              {/* Single toggle mic button on STARTING (left) side — click to start, click again to stop */}
              <button
                type="button"
                className={`mic-btn ${voiceState === "listening" ? "listening" : voiceState === "processing" ? "processing" : ""}`}
                onClick={toggleRecording}
                disabled={busy || voiceState === "processing"}
                title={voiceState === "listening" ? "Click again to stop recording" : "Click to speak"}
                aria-label={voiceState === "listening" ? "Stop recording" : "Start voice command"}
              >
                {voiceState === "processing" ? "…" : "🎤"}
              </button>

              <input
                placeholder='Speak or type… (e.g. "Mere cart mein do paneer tikka add kar do")'
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={busy}
              />

              <button className="btn-primary" type="submit" disabled={busy || !input.trim()}>
                {busy ? "…" : "Send →"}
              </button>
            </form>
          </>
        )}
      </main>

      {/* Right Cart & Tracking Column */}
      <aside className="right-col">
        <CartPanel
          cart={cart}
          preview={preview}
          busy={busy}
          deliveryAddress={user.profile.address || `${user.profile.city} Central`}
          onUpdateQty={handleUpdateQty}
          onRemove={handleRemoveItem}
          onPreview={handlePreviewCheckout}
          onConfirmOrder={handleConfirmOrder}
          onDismissPreview={() => setPreview(null)}
          onAddMoreItems={() => {
            setTab("home");
            if (cart?.restaurant_id) {
              handleOpenMenu(cart.restaurant_id);
            }
          }}
        />
        <OrderTracker order={activeOrder} onCancel={handleCancelOrder} />
      </aside>
      </div>
    </div>
  );
}

export default App;
