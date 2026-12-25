export type ApiMenuItem = {
  id: number
  sku: string
  name: string
  category: string
  price: number
  dine_price: number
  parcel_price: number
  gst_rate: number
  cgst_rate: number
  sgst_rate: number
  container_charge: number
  service_charge: number
  tax_inclusive: boolean
  veg: boolean
  available: boolean
  sold_count: number
}

export type HeldOrder = {
  id: number
  order_no: string
  order_type: 'dine_in' | 'takeaway' | 'delivery'
  created_at: string
  item_count: number
}
export type ApiCustomer = { id: number; name: string; phone: string }

export type TableSlot = 'A' | 'B' | 'C' | 'D' | 'E'

export type ApiTable = {
  id: number
  name: string
  hall: string
  capacity: number
  status?: string
  slots?: TableSlot[]
  occupied_slots?: TableSlot[]
  has_full_order?: boolean
}

export type ActiveTableBill = {
  order_id: number
  order_no: string
  slots: TableSlot[]
  label: string
  item_count: number
  status: string
}

export type OrderDetail = {
  id: number
  order_no: string
  order_type: 'dine_in' | 'takeaway' | 'delivery'
  status: string
  table_id: number | null
  table_name: string | null
  table_label: string | null
  table_slots: TableSlot[]
  delivery_platform: string | null
  source_order_no: string
  customer_id: number | null
  customer_name: string | null
  order_note: string
  items: Array<{
    item_id: number
    name: string
    category: string
    price: number
    veg: boolean
    available: boolean
    quantity: number
    note: string
  }>
}

export type ApiFloorTable = ApiTable & { status: string; active_bills?: ActiveTableBill[] }

export type AppPermission =
  | 'pos' | 'reports' | 'menu' | 'inventory' | 'customers' | 'staff' | 'settings' | 'kds'
  | 'shift' | 'day_close_approve' | '*'

export type ApiUser = {
  id?: number
  username: string
  full_name: string
  restaurant_name: string
  permissions: AppPermission[]
  delivery_platforms: string[]
  outlets: ApiOutlet[]
  outlet_id: number | null
  billing_date?: string
  current_date?: string
}

export type ApiOutlet = { id: number; name: string }

export type SetupSettings = {
  restaurant_name: string
  bill_footer: string
  tax_enabled: boolean
  tax_label: string
  tax_rate: string | null
  global_gst_enabled: boolean
  global_cgst_rate: string
  global_sgst_rate: string
  global_service_enabled: boolean
  global_service_pct: string
  bill_font_size: number
  billing_printer_id: number | null
  delivery_platforms: string[]
}

export type SetupCategory = { id: number; name: string; kitchen_id: number | null; parent_id: number | null }
export type SetupMenuItem = {
  id: number
  sku: string
  name: string
  category_id: number
  category: string
  price: string
  dine_price: string
  parcel_price: string
  cgst_rate: string
  sgst_rate: string
  container_charge: string
  service_charge: string
  veg: boolean
  available: boolean
  gst_applicable: boolean
  gst_rate: string
  tax_inclusive: boolean
  kitchen_id: number | null
}
export type SetupPrinter = {
  id: number
  name: string
  address: string
  kind: 'windows' | 'network' | 'usb'
  paper_mm: 58 | 80
  copies: number
  auto_print: boolean
}
export type SetupKitchen = { id: number; name: string; printer_id: number | null }
export type SetupHall = {
  id: number
  name: string
  description: string
  tables: Array<{ id: number; name: string; capacity: number; status: string; active: boolean; slots?: TableSlot[] }>
}
export type SetupUser = {
  id: number
  username: string
  full_name: string
  role: string
  active: boolean
  permissions: AppPermission[]
}
export type AdminSetup = {
  settings: SetupSettings
  outlet_id: number
  outlets: ApiOutlet[]
  halls: SetupHall[]
  categories: SetupCategory[]
  menu_items: SetupMenuItem[]
  kitchens: SetupKitchen[]
  printers: SetupPrinter[]
  users: SetupUser[]
}

export type ApiKot = {
  id: number
  kot_no: string
  order_no: string
  order_type: string
  table: string
  status: 'pending' | 'preparing' | 'ready' | 'served'
  kind: string
  created_at: string
  items: Array<{ name: string; quantity: number; note: string }>
}

export type BillLineInput = {
  item_id: number
  quantity: number
  note: string
}

export type BillQuote = {
  subtotal: string
  taxable: string
  cgst: string
  sgst: string
  igst: string
  service_charge: string
  container_charge: string
  round_off: string
  total: string
  tax_label: string
}

export type RecentInvoice = {
  id: string
  invoice_id?: number
  customer: string
  type: string
  method: string
  amount: number
  status: string
  time: string
  date?: string
  refunded?: number
  refundable_amount?: number
}

export type RefundRequest = {
  amount: string
  method: 'cash' | 'upi' | 'card' | 'bank'
  reason: string
  manager_username: string
  manager_password: string
}
export type ApprovalRequest = {
  manager_username: string
  manager_password: string
}
export type CancellationRecord = {
  order_no: string
  cashier: string
  approved_by: string
  reason: string
  at: string
}

export type CreatedInvoice = {
  id: number
  order_id: number
  invoice_no: string
  order_no: string
  order_type: string
  table: string | null
  payment_method: string
  amount_received: string
  change: string
  created_at: string
  items: Array<{ name: string; quantity: number; unit_price: string; note: string }>
  totals: BillQuote
  receipt: { restaurant_name: string; footer: string; font_size: number }
}

export type DayEndReport = {
  date: string
  invoices: number
  taxable: string
  cgst: string
  sgst: string
  igst: string
  discount: string
  service_charge: string
  container_charge: string
  tip: string
  delivery_charge: string
  round_off: string
  grand_total: string
  refunds: string
  net_sales: string
  by_method: Record<string, string>
  open_orders: number
  open_tables: number
  unpaid_bills: number
  outstanding_balance: string
  cancelled_bills: number
  refunds_by_method: Record<string, string>
  opening_cash: string
  cash_sales: string
  cash_refunds: string
  expected_cash: string
  actual_cash?: string
  variance?: string
  variance_reason?: string
}

export type DayEndClosing = {
  id: number
  status: 'draft' | 'closed'
  prepared_by: number
  approved_by: number | null
  opening_cash: string
  actual_cash: string
  expected_cash: string
  variance: string
  variance_reason: string
  created_at: string
  closed_at: string | null
}

export type DayEndData = {
  billing_date?: string
  current_date?: string
  report: DayEndReport
  closing: DayEndClosing | null
}

type LoginResponse = {
  token: string
  user: ApiUser
}

const TOKEN_KEY = 'restaurant-pos-token'
const OUTLET_KEY = 'restaurant-pos-outlet'
let selectedOutletId = sessionStorage.getItem(OUTLET_KEY)
let unauthorizedHandler: (() => void) | null = null

async function request<T>(path: string, init: RequestInit = {}, authenticated = true): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body) headers.set('Content-Type', 'application/json')
  if (authenticated) {
    const token = sessionStorage.getItem(TOKEN_KEY)
    if (token) headers.set('Authorization', `Bearer ${token}`)
    if (selectedOutletId) headers.set('X-Outlet-Id', selectedOutletId)
  }
  const response = await fetch(`/api${path}`, { ...init, headers })
  const payload = await response.json().catch(() => null) as { detail?: string } | null
  if (response.status === 401 && authenticated) {
    sessionStorage.removeItem(TOKEN_KEY)
    selectedOutletId = null
    sessionStorage.removeItem(OUTLET_KEY)
    unauthorizedHandler?.()
  }
  if (!response.ok) throw new Error(payload?.detail ?? `Request failed (${response.status})`)
  return payload as T
}

export const posApi = {
  setUnauthorizedHandler(handler: (() => void) | null) {
    unauthorizedHandler = handler
  },
  async login(username: string, password: string) {
    const result = await request<LoginResponse>(
      '/login',
      { method: 'POST', body: JSON.stringify({ username, password }) },
      false,
    )
    sessionStorage.setItem(TOKEN_KEY, result.token)
    return result.user
  },
  async me() {
    return request<ApiUser>('/me')
  },
  setOutletId(id: number | null) {
    selectedOutletId = id === null ? null : String(id)
    if (selectedOutletId) sessionStorage.setItem(OUTLET_KEY, selectedOutletId)
    else sessionStorage.removeItem(OUTLET_KEY)
  },
  menu(orderType: 'dine_in' | 'takeaway' | 'delivery' = 'dine_in') {
    return request<ApiMenuItem[]>(`/menu?order_type=${orderType}`)
  },
  customers() {
    return request<ApiCustomer[]>('/customers')
  },
  createCustomer(payload: { name: string; phone: string }) {
    return request<ApiCustomer>('/customers', { method: 'POST', body: JSON.stringify(payload) })
  },
  tables() {
    return request<ApiTable[]>('/tables')
  },
  floorTables() {
    return request<ApiFloorTable[]>('/tables/floor')
  },
  markTableAvailable(id: number) {
    return request<{ id: number; status: string }>(`/tables/${id}/available`, { method: 'PATCH' })
  },
  quote(lines: BillLineInput[], orderType: 'dine_in' | 'takeaway' | 'delivery') {
    return request<BillQuote>('/billing/quote', { method: 'POST', body: JSON.stringify({ lines, order_type: orderType }) })
  },
  orderDetail(orderId: number) {
    return request<OrderDetail>(`/orders/${orderId}`)
  },
  saveOrder(payload: {
    order_id: number | null
    order_type: 'dine_in' | 'takeaway' | 'delivery'
    table_id: number | null
    table_slots?: TableSlot[]
    delivery_platform: string | null
    source_order_no: string
    customer_id?: number | null
    order_note?: string
    lines: BillLineInput[]
  }) {
    return request<{ id: number; order_no: string; table: string | null; table_slots?: TableSlot[]; kots: string[] }>(
      '/orders',
      { method: 'POST', body: JSON.stringify(payload) },
    )
  },
  heldOrders() {
    return request<HeldOrder[]>('/orders/held')
  },
  holdOrder(payload: {
    order_id: number | null
    order_type: 'dine_in' | 'takeaway' | 'delivery'
    table_id: number | null
    table_slots?: TableSlot[]
    delivery_platform: string | null
    source_order_no: string
    customer_id?: number | null
    order_note?: string
    lines: BillLineInput[]
  }) {
    return request<{ id: number; order_no: string }>('/orders/hold', {
      method: 'POST', body: JSON.stringify(payload),
    })
  },
  resumeOrder(id: number) {
    return request<{ id: number; order_no: string }>(`/orders/${id}/resume`, { method: 'POST' })
  },
  cancelOrder(id: number, payload: ApprovalRequest & { reason: string }) {
    return request<{ id: number; order_no: string; status: string; approved_by: string }>(
      `/orders/${id}/cancel`, { method: 'POST', body: JSON.stringify(payload) },
    )
  },
  createInvoice(payload: {
    order_id: number | null
    order_type: 'dine_in' | 'takeaway' | 'delivery'
    table_id: number | null
    table_slots?: TableSlot[]
    delivery_platform: string | null
    source_order_no: string
    customer_id?: number | null
    order_note?: string
    payment_method: 'cash' | 'upi' | 'card'
    amount_received: string
    lines: BillLineInput[]
  }) {
    return request<CreatedInvoice>('/invoices', { method: 'POST', body: JSON.stringify(payload) })
  },
  invoices() {
    return request<RecentInvoice[]>('/invoices/recent')
  },
  refund(invoiceId: number, payload: RefundRequest) {
    return request<{
      id: number
      note_no: string
      invoice_id: number
      invoice_no: string
      amount: string
      method: string
      reason: string
      created_by: string
      approved_by: string
      at: string
    }>(`/invoices/${invoiceId}/refunds`, { method: 'POST', body: JSON.stringify(payload) })
  },
  cancellations() {
    return request<CancellationRecord[]>('/cancellations')
  },
  cancellationReport(day: string) {
    return request<{
      date: string
      total: number
      cashiers: Array<{ cashier: string; cancellations: number }>
    }>(`/reports/cancellations?business_date=${encodeURIComponent(day)}`)
  },
  dayEnd(day: string) {
    return request<DayEndData>(`/day-end?business_date=${encodeURIComponent(day)}`)
  },
  prepareDayEnd(payload: {
    business_date: string
    opening_cash: string
    actual_cash: string
    variance_reason: string
  }) {
    return request<DayEndData>('/day-end/prepare', { method: 'POST', body: JSON.stringify(payload) })
  },
  closeDayEnd(businessDate?: string) {
    return request<DayEndData>('/day-end/close', {
      method: 'POST',
      body: JSON.stringify(businessDate ? { business_date: businessDate } : {}),
    })
  },
  approveDayEnd(day: string) {
    return request<DayEndData>(`/day-end/${encodeURIComponent(day)}/approve`, { method: 'POST' })
  },
  kots() {
    return request<ApiKot[]>('/kots')
  },
  advanceKot(id: number) {
    return request<{ id: number; status: ApiKot['status'] }>(`/kots/${id}`, { method: 'PATCH' })
  },
  setup() {
    return request<AdminSetup>('/admin/setup')
  },
  createHall(payload: { name: string; description: string }) {
    return request('/admin/halls', { method: 'POST', body: JSON.stringify(payload) })
  },
  createTable(hallId: number, payload: { name: string; capacity?: number; slots?: TableSlot[] }) {
    return request(`/admin/halls/${hallId}/tables`, { method: 'POST', body: JSON.stringify(payload) })
  },
  createTablesBulk(hallId: number, payload: { from_no: number; to_no: number; slots: TableSlot[] }) {
    return request<{ created: Array<{ id: number; name: string; hall: string; slots: TableSlot[] }>; skipped: string[]; slots: TableSlot[] }>(
      `/admin/halls/${hallId}/tables/bulk`,
      { method: 'POST', body: JSON.stringify(payload) },
    )
  },
  createCategory(payload: { name: string; kitchen_id: number | null; parent_id: number | null }) {
    return request('/admin/categories', { method: 'POST', body: JSON.stringify(payload) })
  },
  saveMenuItem(payload: {
    id?: number
    sku: string
    name: string
    category_id: number
    dine_price: string
    parcel_price: string
    veg: boolean
    available: boolean
    gst_applicable: boolean
    cgst_rate: string
    sgst_rate: string
    container_charge: string
    service_charge: string
    tax_inclusive: boolean
    kitchen_id: number | null
  }) {
    const { id, ...body } = payload
    return request(id ? `/admin/menu-items/${id}` : '/admin/menu-items', {
      method: id ? 'PUT' : 'POST',
      body: JSON.stringify(body),
    })
  },
  createPrinter(payload: {
    name: string
    address: string
    kind: 'windows' | 'network' | 'usb'
    paper_mm: 58 | 80
    copies: number
    auto_print: boolean
  }) {
    return request('/admin/printers', { method: 'POST', body: JSON.stringify(payload) })
  },
  createKitchen(payload: { name: string; printer_id: number | null }) {
    return request('/admin/kitchens', { method: 'POST', body: JSON.stringify(payload) })
  },
  updateKitchen(id: number, payload: { name: string; printer_id: number | null }) {
    return request(`/admin/kitchens/${id}`, { method: 'PUT', body: JSON.stringify(payload) })
  },
  saveSettings(payload: SetupSettings) {
    return request<SetupSettings>('/admin/settings', { method: 'PUT', body: JSON.stringify(payload) })
  },
  createOutlet(name: string) {
    return request<ApiOutlet>('/admin/outlets', {
      method: 'POST', body: JSON.stringify({ name }),
    })
  },
  createUser(payload: {
    username: string
    full_name: string
    password: string
    permissions: AppPermission[]
  }) {
    return request('/admin/users', { method: 'POST', body: JSON.stringify(payload) })
  },
  updateUser(id: number, payload: {
    full_name: string
    password: string | null
    active: boolean
    permissions: AppPermission[]
  }) {
    return request(`/admin/users/${id}`, { method: 'PUT', body: JSON.stringify(payload) })
  },
  async logout() {
    try {
      await request('/logout', { method: 'POST' })
    } finally {
      sessionStorage.removeItem(TOKEN_KEY)
    }
  },
  clearToken() {
    sessionStorage.removeItem(TOKEN_KEY)
    selectedOutletId = null
    sessionStorage.removeItem(OUTLET_KEY)
  },
  hasToken() {
    return Boolean(sessionStorage.getItem(TOKEN_KEY))
  },
}
