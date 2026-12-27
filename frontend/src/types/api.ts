export type DietType = "veg" | "jain" | "eggetarian" | "nonveg";

export interface UserProfile {
  address: string | null;
  city: string;
  diet: DietType;
  allergens: string[];
  default_budget: number | null;
}

export interface UserMe {
  id: string;
  name: string;
  email: string;
  is_eval: boolean;
  profile: UserProfile;
}

export interface DishSummary {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  is_available: boolean;
  eta_minutes: number | null;
  distance_km: number | null;
  orderable: boolean;
}

export interface RestaurantSummary {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  estimated_eta_minutes: number | null;
  distance_km: number | null;
  untrusted_description: string;
  description_is_untrusted: boolean;
  matching_dishes: DishSummary[];
}

export interface RestaurantSearchResponse {
  count: number;
  eta_model: string;
  restaurants: RestaurantSummary[];
}

export interface RestaurantMenuResponse {
  restaurant: RestaurantSummary;
  orderable: boolean;
  orderable_note: string | null;
  dish_count: number;
  dishes: DishSummary[];
}

export interface CartItem {
  id: string;
  dish_id: string;
  restaurant_id: string;
  restaurant_name: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  allergens: string[];
  quantity: number;
  unit_price: number;
  line_total: number;
}

export interface CartResponse {
  id: string | null;
  status: string;
  version: number;
  restaurant_id: string | null;
  restaurant_name: string | null;
  items: CartItem[];
  subtotal: number;
  delivery_fee: number;
  taxes: number;
  total: number;
  estimated_eta_minutes: number | null;
  requires_high_value_approval: boolean;
}

export interface OrderPreviewResponse {
  confirmation_id: string;
  expires_at: string;
  cart_id: string;
  cart_version: number;
  restaurant_id: string;
  restaurant_name: string;
  items: CartItem[];
  subtotal: number;
  delivery_fee: number;
  taxes: number;
  total: number;
  estimated_eta_minutes: number;
  requires_high_value_approval: boolean;
  approval_message: string;
}

export interface OrderItem {
  id: string;
  dish_id: string;
  dish_name_snapshot: string;
  quantity: number;
  unit_price_snapshot: number;
  line_total: number;
}

export interface OrderStatusEntry {
  status: string;
  changed_at: string;
}

export interface OrderResponse {
  id: string;
  status: string;
  subtotal: number;
  delivery_fee: number;
  taxes: number;
  total: number;
  address_snapshot: string;
  cancel_reason: string | null;
  created_at: string;
  items: OrderItem[];
  status_history: OrderStatusEntry[];
}

export interface ToolTraceEntry {
  tool: string;
  status: "running" | "completed" | "failed";
  duration_ms: number;
  summary: string;
}

export interface ChatResponse {
  conversation_id: string;
  reply: string;
  intent: string | null;
  language?: string;
  needs_clarification: boolean;
  used_llm: boolean;
  approval_state: string;
  requires_high_value_approval: boolean;
  candidate_restaurants: RestaurantSummary[];
  candidate_dishes: DishSummary[];
  cart_summary: CartResponse | OrderPreviewResponse | null;
  last_order_id: string | null;
  tool_trace: ToolTraceEntry[];
}

export type ApiTokenStatus = "active" | "expired" | "revoked";

export interface ApiTokenMetadata {
  id: string;
  label: string;
  token_prefix: string;
  status: ApiTokenStatus;
  expires_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
  created_at: string;
}

export interface CreatedApiTokenResponse extends ApiTokenMetadata {
  token: string;
  mcp_url: string;
  claude_code_config: string;
  cursor_config: {
    mcpServers: {
      "twiggy-genie": {
        type: string;
        url: string;
        headers: {
          Authorization: string;
        };
      };
    };
  };
}
