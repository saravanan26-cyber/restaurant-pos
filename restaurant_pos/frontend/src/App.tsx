import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Banknote,
  BarChart3,
  Bell,
  Check,
  ChefHat,
  ChevronDown,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  Clock3,
  CreditCard,
  Download,
  LayoutDashboard,
  LogOut,
  Minus,
  MoreHorizontal,
  PackageCheck,
  Pause,
  Plus,
  Printer,
  ReceiptText,
  Search,
  Send,
  Settings2,
  ShoppingBasket,
  Smartphone,
  SlidersHorizontal,
  Sparkles,
  Table2,
  Trash2,
  UtensilsCrossed,
  UsersRound,
  UserRoundCog,
  WalletCards,
  X,
  type LucideIcon,
} from 'lucide-react'
import {
  posApi,
  type ActiveTableBill,
  type AdminSetup,
  type ApiFloorTable,
  type ApiCustomer,
  type ApiKot,
  type ApiMenuItem,
  type ApiOutlet,
  type AppPermission,
  type ApiTable,
  type ApiUser,
  type BillQuote,
  type CancellationRecord,
  type CreatedInvoice,
  type DayEndData,
  type HeldOrder,
  type RecentInvoice,
  type SetupKitchen,
  type SetupPrinter,
  type SetupSettings,
  type SetupUser,
  type TableSlot,
} from './api'

const TABLE_SLOTS: TableSlot[] = ['A', 'B', 'C', 'D', 'E']
import './App.css'

type Page =
  | 'Dashboard'
  | 'POS Billing'
  | 'Tables'
  | 'Kitchen Display'
  | 'Orders'
  | 'Menu'
  | 'Inventory'
  | 'Customers'
  | 'Staff'
  | 'Reports'
  | 'Day End'
  | 'Expenses'
  | 'Settings'
type OrderType = 'Dine in' | 'Takeaway' | 'Delivery'
type PaymentMethod = 'Cash' | 'UPI' | 'Card'
type Category = string

type Product = {
  id: number
  sku: string
  name: string
  category: Exclude<Category, 'All items'>
  price: number
  soldCount: number
  emoji: string
  tone: string
  tag?: string
  available: boolean
  veg: boolean
}

function apiOrderType(type: OrderType): 'dine_in' | 'takeaway' | 'delivery' {
  return type === 'Dine in' ? 'dine_in' : type === 'Takeaway' ? 'takeaway' : 'delivery'
}

type CartLine = { product: Product; quantity: number; note?: string }
type NavEntry = { label: Page; icon: LucideIcon }

const categoryEmoji: Record<string, string> = {
  Starters: '🥗',
  'Main course': '🍛',
  Biryani: '🍚',
  Snacks: '🥟',
  Beverages: '🥤',
  Desserts: '🍰',
}

const workspaceNav: NavEntry[] = [
  { label: 'Tables', icon: Table2 },
  { label: 'POS Billing', icon: ShoppingBasket },
  { label: 'Dashboard', icon: LayoutDashboard },
  { label: 'Kitchen Display', icon: ChefHat },
  { label: 'Orders', icon: ReceiptText },
]

const managementNav: NavEntry[] = [
  { label: 'Menu', icon: UtensilsCrossed },
  { label: 'Inventory', icon: PackageCheck },
  { label: 'Customers', icon: UsersRound },
  { label: 'Staff', icon: UserRoundCog },
  { label: 'Reports', icon: BarChart3 },
  { label: 'Day End', icon: Banknote },
  { label: 'Expenses', icon: WalletCards },
  { label: 'Settings', icon: Settings2 },
]

const rupees = (amount: number) =>
  `₹${amount.toLocaleString('en-IN', {
    minimumFractionDigits: Number.isInteger(amount) ? 0 : 2,
    maximumFractionDigits: 2,
  })}`

function hasPermission(permissions: AppPermission[], permission: AppPermission) {
  return permissions.includes('*') || permissions.includes(permission)
}

function toProduct(item: ApiMenuItem): Product {
  return {
    id: item.id,
    sku: item.sku,
    name: item.name,
    category: item.category,
    price: item.price,
    soldCount: item.sold_count,
    emoji: item.veg ? '🍽️' : '🍛',
    tone: 'rice',
    available: item.available,
    veg: item.veg,
  }
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'An unexpected error occurred.'
}

function App() {
  const [page, setPage] = useState<Page>('Tables')
  const [category, setCategory] = useState<Category>('All items')
  const [search, setSearch] = useState('')
  const [orderType, setOrderType] = useState<OrderType>('Dine in')
  const [table, setTable] = useState('')
  const [tableSlots, setTableSlots] = useState<TableSlot[]>([])
  const [cart, setCart] = useState<CartLine[]>([])
  const [paymentOpen, setPaymentOpen] = useState(false)
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>('UPI')
  const [amountReceived, setAmountReceived] = useState('')
  const [quote, setQuote] = useState<BillQuote | null>(null)
  const [quotedLinesKey, setQuotedLinesKey] = useState('')
  const [quoteLoading, setQuoteLoading] = useState(false)
  const [quoteError, setQuoteError] = useState('')
  const [paymentSubmitting, setPaymentSubmitting] = useState(false)
  const [lastInvoice, setLastInvoice] = useState<CreatedInvoice | null>(null)
  const [receiptOpen, setReceiptOpen] = useState(false)
  const [menuProducts, setMenuProducts] = useState<Product[]>([])
  const [tables, setTables] = useState<ApiTable[]>([])
  const [floorTables, setFloorTables] = useState<ApiFloorTable[]>([])
  const [userName, setUserName] = useState('')
  const [restaurantName, setRestaurantName] = useState('Restaurant POS')
  const [outlets, setOutlets] = useState<ApiOutlet[]>([])
  const [selectedOutletId, setSelectedOutletId] = useState<number | null>(null)
  const [syncing, setSyncing] = useState(false)
  const [permissions, setPermissions] = useState<AppPermission[]>([])
  const [setup, setSetup] = useState<AdminSetup | null>(null)
  const [deliveryPlatforms, setDeliveryPlatforms] = useState<string[]>([])
  const [deliveryPlatform, setDeliveryPlatform] = useState('')
  const [sourceOrderNo, setSourceOrderNo] = useState('')
  const [activeOrderId, setActiveOrderId] = useState<number | null>(null)
  const [activeOrderNo, setActiveOrderNo] = useState('')
  const [authenticated, setAuthenticated] = useState(false)
  const [authReady, setAuthReady] = useState(!posApi.hasToken())
  const [loginError, setLoginError] = useState('')
  const [loginLoading, setLoginLoading] = useState(false)
  const [toast, setToast] = useState('')
  const [orderSearch, setOrderSearch] = useState('')
  const [tickets, setTickets] = useState<ApiKot[]>([])
  const [recentOrders, setRecentOrders] = useState<RecentInvoice[]>([])
  const [heldOrders, setHeldOrders] = useState<HeldOrder[]>([])
  const [customers, setCustomers] = useState<ApiCustomer[]>([])
  const [selectedCustomerId, setSelectedCustomerId] = useState<number | null>(null)
  const [orderNote, setOrderNote] = useState('')
  const [refundTarget, setRefundTarget] = useState<RecentInvoice | null>(null)
  const [cancelApprovalOpen, setCancelApprovalOpen] = useState(false)
  const [currentDate, setCurrentDate] = useState(localBusinessDate)
  const [billingDate, setBillingDate] = useState(localBusinessDate)
  const selectedOutletName = outlets.find((outlet) => outlet.id === selectedOutletId)?.name ?? 'Outlet'
  const linesKey = JSON.stringify(cart.map((line) => [line.product.id, line.quantity, line.note ?? '']))
  const quoteKey = `${orderType}:${linesKey}`
  const currentQuote = quotedLinesKey === quoteKey ? quote : null

  const visibleProducts = useMemo(
    () =>
      menuProducts.filter((product) => {
        const matchesCategory = category === 'All items'
          || (category === 'Frequently sold' ? product.soldCount > 0 : product.category === category)
        const query = search.trim().toLowerCase()
        const matchesSearch = product.name.toLowerCase().includes(query)
          || product.sku.toLowerCase().includes(query)
        return matchesCategory && matchesSearch
      }),
    [category, menuProducts, search],
  )

  const categories = useMemo(
    () => [
      { name: 'All items', emoji: '✦' },
      { name: 'Frequently sold', emoji: '★' },
      ...Array.from(new Set(menuProducts.map((item) => item.category)))
      .map((name) => ({ name, emoji: categoryEmoji[name] ?? '🍽️' }))],
    [menuProducts],
  )
  const subtotal = currentQuote
    ? Number(currentQuote.subtotal)
    : cart.reduce((amount, line) => amount + line.product.price * line.quantity, 0)
  const total = currentQuote ? Number(currentQuote.total) : 0
  const itemCount = cart.reduce((count, line) => count + line.quantity, 0)

  useEffect(() => {
    if (!authenticated || page !== 'POS Billing') return
    function handlePosShortcut(event: KeyboardEvent) {
      const target = event.target
      const editingText = target instanceof HTMLInputElement
        || target instanceof HTMLTextAreaElement
        || target instanceof HTMLSelectElement
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        document.getElementById('pos-menu-search')?.focus()
        return
      }
      if (event.key === 'F4' && !editingText && currentQuote && !quoteLoading) {
        event.preventDefault()
        setPaymentMethod('Cash')
        setAmountReceived(total.toFixed(2))
        setPaymentOpen(true)
      }
    }
    window.addEventListener('keydown', handlePosShortcut)
    return () => window.removeEventListener('keydown', handlePosShortcut)
  }, [authenticated, currentQuote, page, quoteLoading, total])

  async function loadWorkspace(user: ApiUser) {
    if (!Array.isArray(user.permissions) || !Array.isArray(user.delivery_platforms) || !Array.isArray(user.outlets)) {
      throw new Error('The POS API is outdated. Restart the API server and sign in again.')
    }
    const outletId = user.outlet_id ?? user.outlets[0]?.id ?? null
    if (outletId === null) throw new Error('Create or activate an outlet before using the POS.')
    posApi.setOutletId(outletId)
    const canUsePos = hasPermission(user.permissions, 'pos')
    const canSeeInvoices = canUsePos || hasPermission(user.permissions, 'reports')
    const canManageSetup = ['menu', 'settings', 'staff'].some((permission) =>
      hasPermission(user.permissions, permission as AppPermission),
    )
    const [items, availableTables, allTables, invoices, adminSetup, kitchenTickets, heldBillList, customerList] = await Promise.all([
      canUsePos ? posApi.menu(apiOrderType(orderType)) : Promise.resolve([] as ApiMenuItem[]),
      canUsePos ? posApi.tables() : Promise.resolve([] as ApiTable[]),
      canUsePos ? posApi.floorTables() : Promise.resolve([] as ApiFloorTable[]),
      canSeeInvoices ? posApi.invoices() : Promise.resolve([] as RecentInvoice[]),
      canManageSetup ? posApi.setup() : Promise.resolve(null),
      hasPermission(user.permissions, 'kds') ? posApi.kots() : Promise.resolve([] as ApiKot[]),
      canUsePos ? posApi.heldOrders() : Promise.resolve([] as HeldOrder[]),
      canUsePos ? posApi.customers() : Promise.resolve([] as ApiCustomer[]),
    ])
    setUserName(user.full_name)
    setRestaurantName(user.restaurant_name)
    setOutlets(user.outlets)
    setSelectedOutletId(outletId)
    setBillingDate(user.billing_date ?? localBusinessDate())
    setCurrentDate(user.current_date ?? localBusinessDate())
    setPermissions(user.permissions)
    setDeliveryPlatform(user.delivery_platforms[0] ?? '')
    setDeliveryPlatforms(user.delivery_platforms)
    setMenuProducts(items.map(toProduct))
    setTables(availableTables)
    setFloorTables(allTables)
    setTable(availableTables[0] ? String(availableTables[0].id) : '')
    setRecentOrders(invoices)
    setSetup(adminSetup)
    setTickets(kitchenTickets)
    setHeldOrders(heldBillList)
    setCustomers(customerList)
    setPage(
      canUsePos ? 'Tables'
        : hasPermission(user.permissions, 'reports') ? 'Orders'
          : hasPermission(user.permissions, 'kds') ? 'Kitchen Display'
            : hasPermission(user.permissions, 'menu') ? 'Menu'
              : hasPermission(user.permissions, 'settings') ? 'Settings'
                : hasPermission(user.permissions, 'inventory') ? 'Inventory'
                  : hasPermission(user.permissions, 'customers') ? 'Customers'
                    : 'Staff',
    )
    setAuthenticated(true)
  }

  useEffect(() => {
    posApi.setUnauthorizedHandler(() => {
      setAuthenticated(false)
      setCart([])
      setQuote(null)
      setQuotedLinesKey('')
      setQuoteError('')
      setActiveOrderId(null)
      setActiveOrderNo('')
      setLoginError('Session expired. Please sign in again.')
    })
    return () => posApi.setUnauthorizedHandler(null)
  }, [])

  useEffect(() => {
    const updateSystemDate = () => setCurrentDate(localBusinessDate())
    updateSystemDate()
    const timer = window.setInterval(updateSystemDate, 30000)
    return () => window.clearInterval(timer)
  }, [])

  useEffect(() => {
    if (!posApi.hasToken()) return
    let active = true
    posApi.me()
      .then((user) => active ? loadWorkspace(user) : undefined)
      .catch((error: unknown) => {
        posApi.clearToken()
        if (active) setLoginError(errorMessage(error))
      })
      .finally(() => {
        if (active) setAuthReady(true)
      })
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!authenticated || cart.length === 0) {
      setQuote(null)
      setQuotedLinesKey('')
      setQuoteLoading(false)
      setQuoteError('')
      return
    }
    let active = true
    setQuoteLoading(true)
    setQuoteError('')
    posApi.quote(cart.map((line) => ({
      item_id: line.product.id,
      quantity: line.quantity,
      note: line.note ?? '',
    })), apiOrderType(orderType))
      .then((result) => {
        if (active) {
          setQuote(result)
          setQuotedLinesKey(quoteKey)
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setQuote(null)
          setQuoteError(errorMessage(error))
        }
      })
      .finally(() => { if (active) setQuoteLoading(false) })
    return () => { active = false }
  }, [authenticated, cart, quoteKey, orderType])

  useEffect(() => {
    if (!authenticated) return
    let active = true
    posApi.menu(apiOrderType(orderType))
      .then((items) => {
        if (!active) return
        setMenuProducts(items.map(toProduct))
        setCart((current) => current.map((line) => {
          const fresh = items.find((item) => item.id === line.product.id)
          return fresh ? { ...line, product: toProduct(fresh) } : line
        }))
      })
      .catch((error: unknown) => {
        if (active) notify(`Could not load outlet menu: ${errorMessage(error)}`)
      })
    return () => { active = false }
  }, [authenticated, orderType])

  useEffect(() => {
    if (!authenticated || page !== 'Tables' || !hasPermission(permissions, 'pos')) return
    let active = true
    void Promise.all([posApi.tables(), posApi.floorTables()])
      .then(([availableTables, allTables]) => {
        if (!active) return
        setTables(availableTables)
        setFloorTables(allTables)
      })
      .catch(() => {})
    return () => { active = false }
  }, [authenticated, page, permissions])

  useEffect(() => {
    if (!authenticated || page !== 'Kitchen Display') return
    let active = true
    let warned = false
    const refreshTickets = async () => {
      try {
        const latest = await posApi.kots()
        if (active) {
          setTickets(latest)
          warned = false
        }
      } catch (error: unknown) {
        if (active && !warned) {
          notify(`Could not refresh kitchen tickets: ${errorMessage(error)}`)
          warned = true
        }
      }
    }
    void refreshTickets()
    const timer = window.setInterval(() => { void refreshTickets() }, 5000)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [authenticated, page])

  function notify(message: string) {
    setToast(message)
    window.setTimeout(() => setToast(''), 2800)
  }

  async function signIn(username: string, password: string) {
    setLoginLoading(true)
    setLoginError('')
    try {
      const user = await posApi.login(username, password)
      await loadWorkspace(user)
    } catch (error: unknown) {
      posApi.clearToken()
      setLoginError(errorMessage(error))
    } finally {
      setAuthReady(true)
      setLoginLoading(false)
    }
  }

  async function signOut() {
    try {
      await posApi.logout()
    } catch (error: unknown) {
      notify(`Signed out locally; server sign-out failed: ${errorMessage(error)}`)
    }
    setAuthenticated(false)
    setCart([])
    setRecentOrders([])
    setHeldOrders([])
    setSetup(null)
    setDeliveryPlatforms([])
    setTables([])
    setFloorTables([])
    setPermissions([])
    setActiveOrderId(null)
    setActiveOrderNo('')
    setTableSlots([])
    setUserName('')
  }

  async function refreshSetup() {
    const user = await posApi.me()
    const canUsePos = hasPermission(user.permissions, 'pos')
    const [latest, items, availableTables, allTables] = await Promise.all([
      posApi.setup(),
      canUsePos ? posApi.menu(apiOrderType(orderType)) : Promise.resolve([] as ApiMenuItem[]),
      canUsePos ? posApi.tables() : Promise.resolve([] as ApiTable[]),
      canUsePos ? posApi.floorTables() : Promise.resolve([] as ApiFloorTable[]),
    ])
    setSetup(latest)
    setOutlets(user.outlets)
    setRestaurantName(latest.settings.restaurant_name)
    setDeliveryPlatforms(latest.settings.delivery_platforms)
    setMenuProducts(items.map(toProduct))
    setCart((current) => current.map((line) => {
      const fresh = items.find((item) => item.id === line.product.id)
      return fresh ? { ...line, product: toProduct(fresh) } : line
    }))
    setTables(availableTables)
    setFloorTables(allTables)
    setDeliveryPlatform((current) => latest.settings.delivery_platforms.includes(current)
      ? current
      : latest.settings.delivery_platforms[0] ?? '')
  }

  async function switchOutlet(rawId: string) {
    const outletId = Number(rawId)
    if (!Number.isInteger(outletId) || outletId === selectedOutletId) return
    if ((cart.length > 0 || activeOrderId !== null) && !window.confirm('Switching outlets will clear the current unsaved order. Continue?')) return
    const previousId = selectedOutletId
    setSyncing(true)
    setCart([])
    setActiveOrderId(null)
    setActiveOrderNo('')
    setSourceOrderNo('')
    setTableSlots([])
    try {
      posApi.setOutletId(outletId)
      const user = await posApi.me()
      await loadWorkspace(user)
      setPage(page)
      notify('Outlet switched')
    } catch (error: unknown) {
      posApi.setOutletId(previousId)
      notify(`Could not switch outlet: ${errorMessage(error)}`)
    } finally {
      setSyncing(false)
    }
  }

  async function syncWorkspace() {
    setSyncing(true)
    try {
      const [items, availableTables, allTables, invoices, adminSetup, kitchenTickets, heldBillList, customerList] = await Promise.all([
        hasPermission(permissions, 'pos') ? posApi.menu(apiOrderType(orderType)) : Promise.resolve([] as ApiMenuItem[]),
        hasPermission(permissions, 'pos') ? posApi.tables() : Promise.resolve([] as ApiTable[]),
        hasPermission(permissions, 'pos') ? posApi.floorTables() : Promise.resolve([] as ApiFloorTable[]),
        hasPermission(permissions, 'pos') || hasPermission(permissions, 'reports')
          ? posApi.invoices() : Promise.resolve([] as RecentInvoice[]),
        ['menu', 'settings', 'staff'].some((permission) => hasPermission(permissions, permission as AppPermission))
          ? posApi.setup() : Promise.resolve(null),
        hasPermission(permissions, 'kds') ? posApi.kots() : Promise.resolve([] as ApiKot[]),
        hasPermission(permissions, 'pos') ? posApi.heldOrders() : Promise.resolve([] as HeldOrder[]),
        hasPermission(permissions, 'pos') ? posApi.customers() : Promise.resolve([] as ApiCustomer[]),
      ])
      setMenuProducts(items.map(toProduct))
      setCart((current) => current.map((line) => {
        const fresh = items.find((item) => item.id === line.product.id)
        return fresh ? { ...line, product: toProduct(fresh) } : line
      }))
      setTables(availableTables)
      setFloorTables(allTables)
      setRecentOrders(invoices)
      setSetup(adminSetup)
      setTickets(kitchenTickets)
      setHeldOrders(heldBillList)
      setCustomers(customerList)
      if (adminSetup) {
        setRestaurantName(adminSetup.settings.restaurant_name)
        setDeliveryPlatforms(adminSetup.settings.delivery_platforms)
      }
      notify('Outlet data synced from SQL Server')
    } catch (error: unknown) {
      notify(`Could not sync outlet data: ${errorMessage(error)}`)
    } finally {
      setSyncing(false)
    }
  }

  function addToCart(product: Product) {
    if (!product.available) return
    setCart((current) => {
      const existing = current.find((line) => line.product.id === product.id)
      if (existing) {
        return current.map((line) =>
          line.product.id === product.id ? { ...line, quantity: line.quantity + 1 } : line,
        )
      }
      return [...current, { product, quantity: 1 }]
    })
  }

  function updateQuantity(productId: number, change: number) {
    setCart((current) =>
      current
        .map((line) =>
          line.product.id === productId
            ? { ...line, quantity: Math.max(0, line.quantity + change) }
            : line,
        )
        .filter((line) => line.quantity > 0),
    )
  }

  function setQuantity(productId: number, quantity: number) {
    if (!Number.isInteger(quantity) || quantity < 1 || quantity > 500) return
    setCart((current) => current.map((line) =>
      line.product.id === productId ? { ...line, quantity } : line,
    ))
  }

  function updateNote(productId: number, note: string) {
    setCart((current) =>
      current.map((line) => (line.product.id === productId ? { ...line, note } : line)),
    )
  }

  async function openActiveOrder(orderId: number) {
    try {
      const detail = await posApi.orderDetail(orderId)
      const nextOrderType: OrderType =
        detail.order_type === 'dine_in' ? 'Dine in'
          : detail.order_type === 'takeaway' ? 'Takeaway'
            : 'Delivery'
      setOrderType(nextOrderType)
      setTable(detail.table_id ? String(detail.table_id) : '')
      setTableSlots(detail.table_slots ?? [])
      setDeliveryPlatform(detail.delivery_platform ?? '')
      setSourceOrderNo(detail.source_order_no ?? '')
      setSelectedCustomerId(detail.customer_id)
      setOrderNote(detail.order_note)
      setActiveOrderId(detail.id)
      setActiveOrderNo(detail.order_no)
      setCart(detail.items.map((item) => {
        const currentProduct = menuProducts.find((product) => product.id === item.item_id)
        return {
        product: {
          id: item.item_id,
          sku: currentProduct?.sku ?? '',
          name: item.name,
          category: item.category,
          price: item.price,
          soldCount: currentProduct?.soldCount ?? 0,
          emoji: item.veg ? '🍽️' : '🍛',
          tone: 'rice',
          available: item.available,
          veg: item.veg,
        },
        quantity: item.quantity,
        note: item.note,
        }
      }))
      setPage('POS Billing')
    } catch (error: unknown) {
      notify(`Could not load table order: ${errorMessage(error)}`)
    }
  }

  async function placeOrder() {
    if (!cart.length) {
      notify('Add an item before sending the order')
      return
    }
    if (orderType === 'Delivery' && !deliveryPlatform) {
      notify('Choose a delivery platform before sending the order')
      return
    }
    try {
      const saved = await posApi.saveOrder({
        order_id: activeOrderId,
        order_type: orderType === 'Dine in' ? 'dine_in' : orderType === 'Takeaway' ? 'takeaway' : 'delivery',
        table_id: orderType === 'Dine in' ? Number(table) : null,
        table_slots: orderType === 'Dine in' ? tableSlots : [],
        delivery_platform: orderType === 'Delivery' ? deliveryPlatform : null,
        source_order_no: sourceOrderNo.trim(),
        customer_id: selectedCustomerId,
        order_note: orderNote.trim(),
        lines: cart.map((line) => ({
          item_id: line.product.id,
          quantity: line.quantity,
          note: line.note ?? '',
        })),
      })
      setActiveOrderId(saved.id)
      setActiveOrderNo(saved.order_no)
      notify(saved.kots.length ? `Kitchen ticket ${saved.kots.join(', ')} sent` : 'Order saved; there are no new KOT changes')
      void Promise.all([posApi.tables(), posApi.floorTables()])
        .then(([availableTables, allTables]) => {
          setTables(availableTables)
          setFloorTables(allTables)
        })
        .catch(() => {})
      if (hasPermission(permissions, 'kds')) {
        const latestTickets = await posApi.kots()
        setTickets(latestTickets)
      }
    } catch (error: unknown) {
      notify(`Could not send kitchen ticket: ${errorMessage(error)}`)
    }
  }

  async function confirmPayment(method = paymentMethod, receivedAmount = amountReceived) {
    const received = Number(receivedAmount)
    if (!currentQuote || !Number.isFinite(received) || received < total) {
      notify('Amount received must cover the bill total')
      return
    }
    setPaymentSubmitting(true)
    try {
      const invoice = await posApi.createInvoice({
        order_id: activeOrderId,
        order_type: orderType === 'Dine in' ? 'dine_in' : orderType === 'Takeaway' ? 'takeaway' : 'delivery',
        table_id: orderType === 'Dine in' ? Number(table) : null,
        table_slots: orderType === 'Dine in' ? tableSlots : [],
        delivery_platform: orderType === 'Delivery' ? deliveryPlatform : null,
        source_order_no: sourceOrderNo.trim(),
        customer_id: selectedCustomerId,
        order_note: orderNote.trim(),
        payment_method: method === 'Cash' ? 'cash' : method === 'UPI' ? 'upi' : 'card',
        amount_received: receivedAmount,
        lines: cart.map((line) => ({
          item_id: line.product.id,
          quantity: line.quantity,
          note: line.note ?? '',
        })),
      })
      const newOrder: RecentInvoice = {
        id: invoice.invoice_no,
        customer: 'Walk-in guest',
        type: invoice.table ? `Dine in · ${invoice.table}` : invoice.order_type.replace('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase()),
        method: invoice.payment_method.toUpperCase(),
        amount: Number(invoice.totals.total),
        status: 'Paid',
        time: new Date(invoice.created_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' }),
        date: billingDate,
      }
      setLastInvoice(invoice)
      setRecentOrders((orders) => [newOrder, ...orders].slice(0, 100))
      setPaymentOpen(false)
      setReceiptOpen(true)
      setCart([])
      setAmountReceived('')
      setActiveOrderId(null)
      setActiveOrderNo('')
      setSourceOrderNo('')
      setTableSlots([])
      setSelectedCustomerId(null)
      setOrderNote('')
      void Promise.all([posApi.tables(), posApi.floorTables()])
        .then(([availableTables, allTables]) => {
          setTables(availableTables)
          setFloorTables(allTables)
          setTable((selected) => availableTables.some((item) => String(item.id) === selected)
            ? selected
            : String(availableTables[0]?.id ?? ''))
        })
        .catch((error: unknown) => notify(`Could not refresh available tables: ${errorMessage(error)}`))
    } catch (error: unknown) {
      notify(`Payment was not saved: ${errorMessage(error)}`)
    } finally {
      setPaymentSubmitting(false)
    }
  }

  function saveAsHeld() {
    if (!cart.length) {
      notify('There is no order to hold')
      return
    }
    void holdCurrentBill()
  }

  async function holdCurrentBill() {
    try {
      const held = await posApi.holdOrder({
        order_id: activeOrderId,
        order_type: apiOrderType(orderType),
        table_id: orderType === 'Dine in' ? Number(table) : null,
        table_slots: orderType === 'Dine in' ? tableSlots : [],
        delivery_platform: orderType === 'Delivery' ? deliveryPlatform : null,
        source_order_no: sourceOrderNo.trim(),
        customer_id: selectedCustomerId,
        order_note: orderNote.trim(),
        lines: cart.map((line) => ({
          item_id: line.product.id,
          quantity: line.quantity,
          note: line.note ?? '',
        })),
      })
      setCart([])
      setActiveOrderId(null)
      setActiveOrderNo('')
      setSourceOrderNo('')
      setTableSlots([])
      setHeldOrders(await posApi.heldOrders())
      notify(`${held.order_no} held for later`)
    } catch (error: unknown) {
      notify(`Could not hold bill: ${errorMessage(error)}`)
    }
  }

  async function resumeHeldOrder(orderId: number) {
    try {
      await posApi.resumeOrder(orderId)
      setHeldOrders((current) => current.filter((order) => order.id !== orderId))
      await openActiveOrder(orderId)
      notify('Held bill resumed')
    } catch (error: unknown) {
      notify(`Could not resume bill: ${errorMessage(error)}`)
    }
  }

  async function submitRefund(payload: {
    amount: string
    method: 'cash' | 'upi' | 'card' | 'bank'
    reason: string
    manager_username: string
    manager_password: string
  }) {
    if (!refundTarget?.invoice_id) return
    try {
      const saved = await posApi.refund(refundTarget.invoice_id, payload)
      setRecentOrders(await posApi.invoices())
      setRefundTarget(null)
      notify(`Refund ${saved.note_no} saved against ${saved.invoice_no}`)
    } catch (error: unknown) {
      notify(`Could not save refund: ${errorMessage(error)}`)
    }
  }

  async function submitBillCancellation(payload: {
    reason: string
    manager_username: string
    manager_password: string
  }) {
    if (activeOrderId === null) return
    try {
      const cancelled = await posApi.cancelOrder(activeOrderId, payload)
      setCancelApprovalOpen(false)
      setCart([])
      setActiveOrderId(null)
      setActiveOrderNo('')
      setSourceOrderNo('')
      setTableSlots([])
      setTables(await posApi.tables())
      setFloorTables(await posApi.floorTables())
      notify(`${cancelled.order_no} cancelled with manager approval`)
    } catch (error: unknown) {
      notify(`Could not cancel bill: ${errorMessage(error)}`)
    }
  }

  const filteredOrders = recentOrders.filter((order) =>
    `${order.id} ${order.customer} ${order.type}`.toLowerCase().includes(orderSearch.toLowerCase()),
  )
  const visibleWorkspaceNav = workspaceNav.filter(({ label }) => {
    if (label === 'Dashboard' || label === 'POS Billing' || label === 'Tables') return hasPermission(permissions, 'pos')
    if (label === 'Kitchen Display') return hasPermission(permissions, 'kds')
    return hasPermission(permissions, 'pos') || hasPermission(permissions, 'reports')
  })
  const visibleManagementNav = managementNav.filter(({ label }) => {
    const required: Record<string, AppPermission> = {
      Menu: 'menu', Inventory: 'inventory', Customers: 'customers', Staff: 'staff',
      Reports: 'reports', 'Day End': 'shift', Expenses: 'settings', Settings: 'settings',
    }
    return label === 'Day End'
      ? hasPermission(permissions, 'shift') || hasPermission(permissions, 'reports') || hasPermission(permissions, 'day_close_approve')
      : hasPermission(permissions, required[label])
  })

  if (!authReady) return <div className="app-loading">Connecting to the restaurant database…</div>
  if (!authenticated) return <LoginScreen error={loginError} loading={loginLoading} onSubmit={signIn} />

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><UtensilsCrossed size={21} strokeWidth={2.2} /></div>
          <div className="brand-copy">
            <strong>{restaurantName}</strong>
            <span>RESTAURANT OS</span>
          </div>
          <button className="icon-button branch-trigger" aria-label="Select branch"><ChevronDown size={16} /></button>
        </div>

        <div className="branch-card">
          <div className="branch-avatar">{outlets.find((outlet) => outlet.id === selectedOutletId)?.name.slice(0, 1).toUpperCase() ?? 'O'}</div>
          <div className="branch-info">
            <strong>Outlet / Hall</strong>
            <select
              aria-label="Select outlet or hall"
              value={selectedOutletId ?? ''}
              onChange={(event) => void switchOutlet(event.target.value)}
              disabled={syncing}
            >
              {outlets.map((outlet) => <option key={outlet.id} value={outlet.id}>{outlet.name}</option>)}
            </select>
          </div>
          <span className="online-dot" title="Online" />
        </div>

        <div className="nav-caption">WORKSPACE</div>
        <nav className="nav-list" aria-label="Workspace">
          {visibleWorkspaceNav.map((entry) => (
            <NavButton key={entry.label} entry={entry} active={page === entry.label} onClick={() => setPage(entry.label)} ticketCount={tickets.length} />
          ))}
        </nav>
        {visibleManagementNav.length > 0 && <>
          <div className="nav-caption management-caption">MANAGEMENT</div>
          <nav className="nav-list" aria-label="Management">
            {visibleManagementNav.map((entry) => (
              <NavButton key={entry.label} entry={entry} active={page === entry.label} onClick={() => setPage(entry.label)} ticketCount={tickets.length} />
            ))}
          </nav>
        </>}

        <div className="sidebar-spacer" />
        <div className="sidebar-help">
          <div className="help-icon"><Sparkles size={16} /></div>
          <strong>Need a hand?</strong>
          <p>Our support team is just a message away.</p>
          <button onClick={() => notify('Support chat is coming soon')}>Contact support <ArrowRight size={14} /></button>
        </div>
        <div className="profile-row">
          <div className="profile-avatar">{userName.slice(0, 2).toUpperCase()}</div>
          <div className="profile-copy"><strong>{userName}</strong><span>Signed in</span></div>
          <button className="icon-button" aria-label="Sign out" onClick={signOut}><LogOut size={17} /></button>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb"><span>{selectedOutletName}</span><ChevronRight size={14} /><strong>{page}</strong></div>
          <div className="topbar-actions">
            <div className="date-pair" aria-label="System and billing dates">
              <div className="topbar-date-pill">
                <small>CURRENT DATE</small>
                <strong>{formatDisplayDate(currentDate)}</strong>
              </div>
              <div className="topbar-date-pill billing-date-pill">
                <small>BILLING DATE</small>
                <strong>{formatDisplayDate(billingDate)}</strong>
              </div>
            </div>
            <div className="service-status"><span className="online-dot" /> Online</div>
            <button className="icon-button notification-button" aria-label="Notifications" onClick={() => notify('You’re all caught up')}>
              <Bell size={18} /><i />
            </button>
            <div className="top-profile"><div className="profile-avatar small">{userName.slice(0, 2).toUpperCase()}</div><span>{userName}</span></div>
          </div>
        </header>

        {page === 'POS Billing' ? (
          <PosPage
            category={category}
            cart={cart}
            categories={categories}
            itemCount={itemCount}
            orderType={orderType}
            products={visibleProducts}
            allProducts={menuProducts}
            heldOrders={heldOrders}
            search={search}
            subtotal={subtotal}
            quote={quote}
            table={table}
            tableSlots={tableSlots}
            tables={tables}
            floorTables={floorTables}
            deliveryPlatforms={deliveryPlatforms}
            deliveryPlatform={deliveryPlatform}
            sourceOrderNo={sourceOrderNo}
            orderLocked={activeOrderId !== null}
            activeOrderNo={activeOrderNo}
            total={total}
            userName={userName}
            quoteLoading={quoteLoading}
            quoteError={quoteError}
            syncing={syncing}
            onAdd={addToCart}
            onCategory={setCategory}
            onClear={() => {
              if (activeOrderId !== null) {
                notify('Hold the running bill before clearing its cart.')
                return
              }
              if (window.confirm('Clear every item from this bill?')) {
                setCart([])
                notify('Order cleared')
              }
            }}
            onHold={saveAsHeld}
            onResumeHeld={(orderId) => void resumeHeldOrder(orderId)}
            onCancel={() => setCancelApprovalOpen(true)}
            onCashCheckout={() => void confirmPayment('Cash', total.toFixed(2))}
            onPay={() => {
              if (!currentQuote || quoteLoading) return
              setAmountReceived(total.toFixed(2))
              setPaymentOpen(true)
            }}
            onPlace={placeOrder}
            onSearch={setSearch}
            onTable={(value) => { setTable(value); setTableSlots([]) }}
            onType={setOrderType}
            onDeliveryPlatform={setDeliveryPlatform}
            onSourceOrderNo={setSourceOrderNo}
            onUpdate={updateQuantity}
            onSetQuantity={setQuantity}
            onNote={updateNote}
            onNotify={notify}
            onSync={() => void syncWorkspace()}
          />
        ) : page === 'Dashboard' ? (
          <DashboardPage recentOrders={recentOrders} onNavigate={setPage} />
        ) : page === 'Tables' ? (
          <TablesPage
            outletName={selectedOutletName}
            tables={floorTables}
            onOpen={(tableId, slots = []) => {
              if (activeOrderId !== null) {
                setCart([])
                setActiveOrderId(null)
                setActiveOrderNo('')
              }
              setTable(tableId)
              setTableSlots(slots)
              setOrderType('Dine in')
              setPage('POS Billing')
            }}
            onOpenOrder={(orderId) => void openActiveOrder(orderId)}
            onMarkAvailable={async (tableId) => {
              try {
                await posApi.markTableAvailable(tableId)
                const [availableTables, allTables] = await Promise.all([posApi.tables(), posApi.floorTables()])
                setTables(availableTables)
                setFloorTables(allTables)
                notify('Table marked available')
              } catch (error: unknown) {
                notify(`Could not update table: ${errorMessage(error)}`)
              }
            }}
          />
        ) : page === 'Kitchen Display' ? (
          <KitchenPage tickets={tickets} onAdvance={async (ticketId) => {
            try {
              await posApi.advanceKot(ticketId)
              setTickets(await posApi.kots())
            } catch (error: unknown) {
              notify(`Could not update kitchen ticket: ${errorMessage(error)}`)
            }
          }} />
        ) : page === 'Orders' ? (
          <OrdersPage
            outletName={selectedOutletName}
            orders={filteredOrders}
            search={orderSearch}
            onSearch={setOrderSearch}
            onRefund={setRefundTarget}
          />
        ) : page === 'Day End' ? (
          <DayEndPage
            key={selectedOutletId ?? 'none'}
            outletName={selectedOutletName}
            permissions={permissions}
            billingDate={billingDate}
            currentDate={currentDate}
            onDayEnded={(nextBillingDate) => {
              setBillingDate(nextBillingDate)
              notify(`Day End completed. Billing date changed to ${formatDisplayDate(nextBillingDate)}`)
              void syncWorkspace()
            }}
          />
        ) : page === 'Reports' ? (
          <ReportsPage outletName={selectedOutletName} orders={recentOrders} />
        ) : (
          <ManagementPage page={page} onNotify={notify} setup={setup} onRefresh={refreshSetup} />
        )}
      </main>

      {paymentOpen && currentQuote && (
        <PaymentModal
          amountReceived={amountReceived}
          method={paymentMethod}
          subtotal={subtotal}
      quote={currentQuote}
          total={total}
          onAmount={setAmountReceived}
          onClose={() => setPaymentOpen(false)}
          onConfirm={confirmPayment}
          onMethod={(method) => {
            setPaymentMethod(method)
            if (method !== 'Cash') setAmountReceived(total.toFixed(2))
          }}
          submitting={paymentSubmitting}
        />
      )}

      {receiptOpen && lastInvoice && (
        <ReceiptModal invoice={lastInvoice} onClose={() => setReceiptOpen(false)} />
      )}
      {refundTarget && <RefundModal invoice={refundTarget} onClose={() => setRefundTarget(null)} onSubmit={submitRefund} />}
      {cancelApprovalOpen && <CancellationModal onClose={() => setCancelApprovalOpen(false)} onSubmit={submitBillCancellation} />}
      {toast && <div className="toast"><CircleCheck size={18} />{toast}</div>}
    </div>
  )
}

function NavButton({ entry, active, onClick, ticketCount }: { entry: NavEntry; active: boolean; onClick: () => void; ticketCount: number }) {
  const Icon = entry.icon
  return (
    <button className={`nav-item ${active ? 'active' : ''}`} onClick={onClick} aria-label={entry.label} title={entry.label}>
      <Icon size={18} strokeWidth={active ? 2.2 : 1.8} /><span>{entry.label}</span>
      {entry.label === 'Kitchen Display' && ticketCount > 0 && <span className="nav-count">{ticketCount}</span>}
    </button>
  )
}

function PosPage(props: {
  category: Category
  cart: CartLine[]
  categories: { name: Category; emoji: string }[]
  itemCount: number
  orderType: OrderType
  products: Product[]
  allProducts: Product[]
  heldOrders: HeldOrder[]
  search: string
  subtotal: number
  quote: BillQuote | null
  table: string
  tableSlots: TableSlot[]
  tables: ApiTable[]
  floorTables: ApiFloorTable[]
  deliveryPlatforms: string[]
  deliveryPlatform: string
  sourceOrderNo: string
  orderLocked: boolean
  activeOrderNo: string
  total: number
  userName: string
  quoteLoading: boolean
  quoteError: string
  syncing: boolean
  onSync: () => void
  onAdd: (product: Product) => void
  onCategory: (category: Category) => void
  onClear: () => void
  onHold: () => void
  onResumeHeld: (orderId: number) => void
  onCancel: () => void
  onCashCheckout: () => void
  onPay: () => void
  onPlace: () => void
  onSearch: (value: string) => void
  onTable: (value: string) => void
  onType: (type: OrderType) => void
  onDeliveryPlatform: (value: string) => void
  onSourceOrderNo: (value: string) => void
  onUpdate: (productId: number, change: number) => void
  onSetQuantity: (productId: number, quantity: number) => void
  onNote: (productId: number, note: string) => void
  onNotify: (message: string) => void
}) {
  const {
    category, cart, categories, itemCount, orderType, products: filteredProducts, search, subtotal, quote, table, tableSlots, tables, floorTables,
    allProducts, heldOrders,
    deliveryPlatforms, deliveryPlatform, sourceOrderNo, orderLocked, activeOrderNo, total, userName, quoteLoading, quoteError,
    syncing, onSync,
    onAdd, onCategory, onClear, onHold, onResumeHeld, onCancel, onCashCheckout, onPay, onPlace, onSearch, onTable, onType,
    onDeliveryPlatform, onSourceOrderNo, onUpdate, onSetQuantity, onNote, onNotify,
  } = props
  const [heldListOpen, setHeldListOpen] = useState(false)
  const orderTypes: OrderType[] = ['Dine in', 'Takeaway', 'Delivery']
  const selectedTable = tables.find((item) => String(item.id) === table)
    ?? floorTables.find((item) => String(item.id) === table)
  const selectedTableLabel = selectedTable
    ? (tableSlots.length > 0 ? `${selectedTable.name} (${tableSlots.join(',')})` : selectedTable.name)
    : ''
  const paymentReady = Boolean(
    cart.length && quote && !quoteLoading
    && (orderType !== 'Dine in' || selectedTable)
    && (orderType !== 'Delivery' || deliveryPlatform),
  )
  const shortName = userName.split(' ')[0] || 'there'

  return (
    <div className="pos-layout">
      <section className="menu-panel">
        <div className="page-heading pos-heading">
          <div>
            <div className="eyebrow"><span className="live-dot" /> LIVE MENU · SQL SERVER</div>
            <h1>Good afternoon, {shortName} <span className="wave">✦</span></h1>
            <p>Menu and billing are connected to your SQL Server data.</p>
          </div>
          <button className="date-chip" onClick={onSync} disabled={syncing}>
            <span className="date-icon"><Download size={15} /></span>{syncing ? 'Syncing…' : 'Download / Sync'}
          </button>
        </div>

        <div className="pos-controls">
          <div className="order-type-switch">
            {orderTypes.map((type) => (
              <button key={type} className={orderType === type ? 'selected' : ''} onClick={() => onType(type)} disabled={orderLocked}>
                {type === 'Dine in' ? <Table2 size={16} /> : type === 'Takeaway' ? <ShoppingBasket size={16} /> : <Send size={16} />}
                {type}
              </button>
            ))}
          </div>
          {orderType === 'Dine in' ? (
            <label className="table-select">
              <span className="table-select-icon"><Table2 size={16} /></span>
              <span><small>{tableSlots.length > 0 ? 'SOLO BILL TABLE' : 'AVAILABLE TABLE'}</small><strong>{selectedTableLabel || 'Select a table'}</strong></span>
              <select aria-label="Available table" value={table} onChange={(event) => onTable(event.target.value)} disabled={orderLocked}>
                <option value="">{tables.length ? 'Select table' : 'No available tables'}</option>
                {tables.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.hall}</option>)}
              </select>
              <ChevronDown size={15} />
            </label>
          ) : orderType === 'Delivery' ? (
            <div className="delivery-fields">
              <label className="table-select">
                <span className="table-select-icon"><Send size={15} /></span>
                <span><small>DELIVERY PLATFORM</small><strong>{deliveryPlatform || 'Select platform'}</strong></span>
                <select aria-label="Delivery platform" value={deliveryPlatform} onChange={(event) => onDeliveryPlatform(event.target.value)} disabled={orderLocked}>
                  <option value="">Select platform</option>
                  {deliveryPlatforms.map((platform) => <option key={platform} value={platform}>{platform}</option>)}
                </select>
                <ChevronDown size={15} />
              </label>
              <input
                className="source-order-input"
                aria-label="Platform order ID"
                placeholder="Platform order ID (optional)"
                value={sourceOrderNo}
                onChange={(event) => onSourceOrderNo(event.target.value)}
              />
            </div>
          ) : (
            <div className="token-chip"><span className="token-dot" /> Next token <strong>#042</strong></div>
          )}
        </div>

        <div className="menu-tools">
          <div className="section-title"><h2>Explore menu</h2><span className="muted-count">{filteredProducts.length} items</span></div>
          <label className="search-box">
            <Search size={17} />
            <input
              id="pos-menu-search"
              value={search}
              onChange={(event) => onSearch(event.target.value)}
              onKeyDown={(event) => {
                if (event.key !== 'Enter') return
                const code = search.trim().toLowerCase()
                const exactCode = allProducts.find((product) => product.sku.trim().toLowerCase() === code)
                const match = exactCode ?? (filteredProducts.length === 1 ? filteredProducts[0] : undefined)
                if (!match) return
                event.preventDefault()
                if (!match.available) {
                  onNotify(`${match.name} is sold out.`)
                  return
                }
                onAdd(match)
                onSearch('')
              }}
              placeholder="Search dishes or scan food code..."
            />
            <kbd>Ctrl K</kbd>
          </label>
        </div>

        <div className="category-row">
          {categories.map((item) => (
            <button key={item.name} className={`category-chip ${category === item.name ? 'active' : ''}`} onClick={() => onCategory(item.name)}>
              <span>{item.emoji}</span>{item.name}
            </button>
          ))}
          <button className="filter-button" aria-label="More filters"><SlidersHorizontal size={17} /></button>
        </div>

        <div className="menu-grid">
          {filteredProducts.map((product) => (
            <ProductCard key={product.id} product={product} onAdd={() => onAdd(product)} />
          ))}
          {filteredProducts.length === 0 && (
            <div className="empty-search">
              <div className="empty-search-icon"><Search size={22} /></div>
              <strong>{categories.length === 1 ? 'No active menu items' : 'No dishes found'}</strong>
              <span>{categories.length === 1 ? 'Add a category and menu items in Menu management to enable billing.' : 'Try another search or category.'}</span>
            </div>
          )}
        </div>
      </section>

      <aside className="order-panel">
        <div className="order-panel-header">
          <div>
            <div className="order-label"><span className="order-live" /> CURRENT ORDER</div>
            <h2>{activeOrderNo ? 'Running bill' : 'New bill'} <span className="order-number">{activeOrderNo || 'Draft'}</span></h2>
          </div>
          <button className="icon-button subtle" aria-label="Order options"><MoreHorizontal size={20} /></button>
        </div>
        <div className="order-meta">
          <span className="meta-pill"><span className="meta-dot" />{orderType}</span>
          {orderType === 'Dine in' && <span className="meta-pill table-meta"><Table2 size={13} />Table {selectedTableLabel || '—'}</span>}
          <button className="add-customer" onClick={() => onNotify('Customer lookup is available in the Customers section.')}>
            <Plus size={14} /> Add customer
          </button>
        </div>

        <div className="cart-heading">
          <div><h3>Order items</h3><span>{itemCount} items</span></div>
          {cart.length > 0 && <button className="clear-link" onClick={onClear}><Trash2 size={14} /> Clear</button>}
        </div>

        <div className="cart-list">
          {cart.map((line) => (
            <CartItem key={line.product.id} line={line} onUpdate={onUpdate} onSetQuantity={onSetQuantity} onNote={onNote} />
          ))}
          {cart.length === 0 && (
            <div className="cart-empty">
              <div className="cart-empty-icon"><ShoppingBasket size={23} /></div>
              <strong>Your order is empty</strong>
              <span>Add a dish from the menu to get started.</span>
            </div>
          )}
          {cart.length > 0 && <button className="add-note-button" onClick={() => onNotify('Add kitchen instructions with “Add note” under an item.')}><Plus size={14} /> Add order note</button>}
        </div>

        <div className="bill-summary">
          <div className="bill-row"><span>Subtotal</span><strong>{rupees(subtotal)}</strong></div>
          {quote && Number(quote.cgst) > 0 && <div className="bill-row"><span>{quote.tax_label} · CGST</span><strong>{rupees(Number(quote.cgst))}</strong></div>}
          {quote && Number(quote.sgst) > 0 && <div className="bill-row"><span>{quote.tax_label} · SGST</span><strong>{rupees(Number(quote.sgst))}</strong></div>}
          {quote && Number(quote.igst) > 0 && <div className="bill-row"><span>IGST</span><strong>{rupees(Number(quote.igst))}</strong></div>}
          {quote && Number(quote.service_charge) > 0 && <div className="bill-row"><span>Service charge</span><strong>{rupees(Number(quote.service_charge))}</strong></div>}
          {quote && Number(quote.container_charge) > 0 && <div className="bill-row"><span>Container charge</span><strong>{rupees(Number(quote.container_charge))}</strong></div>}
          {quote && Number(quote.round_off) !== 0 && <div className="bill-row"><span>Round off</span><strong>{rupees(Number(quote.round_off))}</strong></div>}
          <div className="bill-divider" />
          <div className="bill-total"><span>Total payable</span><strong>{quoteLoading ? 'Calculating…' : rupees(total)}</strong></div>
          <div className={`tax-note ${quoteError ? 'error' : ''}`}>{quoteError || (quote ? 'Tax calculated from your menu settings' : 'Add items to calculate the bill')}</div>
        </div>

        <div className="order-actions">
          <div className="held-bill-control">
            <button type="button" className="secondary-action" onClick={() => setHeldListOpen((open) => !open)}>
              <Pause size={15} /> Held bills{heldOrders.length ? ` · ${heldOrders.length}` : ''}
            </button>
            {heldListOpen && <div className="held-bill-list">
              {heldOrders.length ? heldOrders.map((order) => (
                <button key={order.id} type="button" onClick={() => {
                  setHeldListOpen(false)
                  onResumeHeld(order.id)
                }}>
                  <strong>{order.order_no}</strong>
                  <span>{order.item_count} item{order.item_count === 1 ? '' : 's'} · {new Date(order.created_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}</span>
                </button>
              )) : <span className="held-bill-empty">No held bills</span>}
            </div>}
          </div>
          <div className="secondary-actions">
            <button className="secondary-action" onClick={onHold}><Pause size={15} /> Hold</button>
            <button className="secondary-action" onClick={onPlace}><Send size={15} /> Send KOT</button>
          </div>
          {orderLocked && <button className="secondary-action cancel-bill-button" onClick={onCancel}><X size={15} /> Cancel bill</button>}
          <button className="secondary-action cash-checkout-button" onClick={onCashCheckout} disabled={!paymentReady}>
            <Banknote size={15} /> Cash · exact amount
          </button>
          <button className="pay-button" onClick={onPay} disabled={!paymentReady}>
            <span><CreditCard size={18} /> Pay now</span><strong>{rupees(total)} <ArrowRight size={16} /></strong>
          </button>
          <div className="secure-note"><CircleCheck size={13} /> Secure checkout · Receipt prints after payment</div>
        </div>
      </aside>
    </div>
  )
}

function ProductCard({ product, onAdd }: { product: Product; onAdd: () => void }) {
  return (
    <button className={`product-card ${!product.available ? 'unavailable' : ''}`} onClick={onAdd} disabled={!product.available}>
      <div className={`product-art art-${product.tone}`}>
        <span className={`food-mark ${product.veg ? 'veg' : 'nonveg'}`} title={product.veg ? 'Vegetarian' : 'Non-vegetarian'}><i /></span>
        {product.tag && <span className="product-tag">{product.tag}</span>}
        <span className="food-emoji" aria-hidden="true">{product.emoji}</span>
        {!product.available && <span className="sold-overlay">Sold out</span>}
        {product.available && <span className="quick-add"><Plus size={16} /></span>}
      </div>
      <div className="product-details">
        <span className="product-category">{product.category}</span>
        <strong>{product.name}</strong>
        <div className="product-bottom"><span>{product.price ? rupees(product.price) : '—'}</span><small><Clock3 size={12} /> 12 min</small></div>
      </div>
    </button>
  )
}

function CartItem({
  line, onUpdate, onSetQuantity, onNote,
}: {
  line: CartLine
  onUpdate: (productId: number, change: number) => void
  onSetQuantity: (productId: number, quantity: number) => void
  onNote: (productId: number, note: string) => void
}) {
  const [editingNote, setEditingNote] = useState(false)
  const [draftNote, setDraftNote] = useState(line.note ?? '')
  const [editingQuantity, setEditingQuantity] = useState(false)
  const [quantityDraft, setQuantityDraft] = useState(String(line.quantity))
  const cancelQuantityCommit = useRef(false)
  useEffect(() => setQuantityDraft(String(line.quantity)), [line.quantity])

  function commitQuantity() {
    const quantity = Number(quantityDraft)
    if (Number.isInteger(quantity) && quantity >= 1 && quantity <= 500) {
      onSetQuantity(line.product.id, quantity)
    } else {
      setQuantityDraft(String(line.quantity))
    }
    setEditingQuantity(false)
  }

  return (
    <div className="cart-item">
      <div className={`cart-thumb art-${line.product.tone}`}>{line.product.emoji}</div>
      <div className="cart-item-info">
        <strong>{line.product.name}</strong>
        {editingNote ? (
          <div className="note-editor">
            <input autoFocus value={draftNote} onChange={(event) => setDraftNote(event.target.value)} placeholder="Kitchen instruction" />
            <button onClick={() => { onNote(line.product.id, draftNote.trim()); setEditingNote(false) }}>Save</button>
          </div>
        ) : (
          <button className={`cart-item-note ${line.note ? 'has-note' : ''}`} onClick={() => setEditingNote(true)}>
            {line.note ? <><span />{line.note}<small>Edit</small></> : <><Plus size={10} /> Add note</>}
          </button>
        )}
        <div className="cart-line-bottom">
          <span className="cart-unit">{rupees(line.product.price)} <small>× {line.quantity}</small></span>
          <div className="qty-stepper">
            <button aria-label={`Decrease ${line.product.name}`} onClick={() => onUpdate(line.product.id, -1)}><Minus size={13} /></button>
            {editingQuantity ? (
              <input
                aria-label={`Set quantity for ${line.product.name}`}
                type="number"
                min="1"
                max="500"
                autoFocus
                value={quantityDraft}
                onChange={(event) => setQuantityDraft(event.target.value)}
                onBlur={() => {
                  if (cancelQuantityCommit.current) {
                    cancelQuantityCommit.current = false
                    return
                  }
                  commitQuantity()
                }}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') commitQuantity()
                  if (event.key === 'Escape') {
                    cancelQuantityCommit.current = true
                    setQuantityDraft(String(line.quantity))
                    setEditingQuantity(false)
                  }
                }}
              />
            ) : (
              <button type="button" className="quantity-value" onClick={() => setEditingQuantity(true)} aria-label={`Edit quantity for ${line.product.name}`}>
                {line.quantity}
              </button>
            )}
            <button aria-label={`Increase ${line.product.name}`} onClick={() => onUpdate(line.product.id, 1)}><Plus size={13} /></button>
          </div>
        </div>
      </div>
      <strong className="cart-line-total">{rupees(line.product.price * line.quantity)}</strong>
    </div>
  )
}

function PageTitle({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: React.ReactNode }) {
  return (
    <div className="page-title-row">
      <div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>
      {action}
    </div>
  )
}

function DashboardPage({ recentOrders, onNavigate }: { recentOrders: Array<{ id: string; customer: string; type: string; method: string; amount: number; status: string; time: string }>; onNavigate: (page: Page) => void }) {
  return (
    <div className="content-page">
      <PageTitle eyebrow="FRIDAY, JULY 18, 2025" title="Your restaurant at a glance" description="Here’s how Saffron & Stone is performing today." action={<button className="outline-button"><span className="date-icon"><Clock3 size={15} /></span> Today <ChevronDown size={14} /></button>} />
      <div className="metric-grid">
        <MetricCard title="Total sales" value="₹48,290" change="+12.8%" positive icon={Banknote} detail="vs. yesterday" />
        <MetricCard title="Total orders" value="126" change="+8.2%" positive icon={ReceiptText} detail="vs. yesterday" />
        <MetricCard title="Average bill" value="₹383" change="+4.6%" positive icon={BarChart3} detail="vs. yesterday" />
        <MetricCard title="Pending orders" value="08" change="2 delayed" icon={Clock3} detail="Needs attention" />
      </div>
      <div className="dashboard-grid">
        <section className="surface-card sales-card">
          <div className="card-heading"><div><h2>Sales overview</h2><p>Revenue across the week</p></div><div className="segmented-control"><button className="active">Week</button><button>Month</button><button>Year</button></div></div>
          <div className="chart-summary"><strong>₹48,290</strong><span className="trend-positive"><ArrowUpRight size={15} /> 12.8%</span><small>vs. last week</small></div>
          <div className="bar-chart" aria-label="Weekly sales chart">
            {[42, 66, 54, 82, 61, 93, 73].map((height, index) => (
              <div className="bar-column" key={index}><div className={`chart-bar ${index === 5 ? 'highlight' : ''}`} style={{ height: `${height}%` }} /><span>{['M', 'T', 'W', 'T', 'F', 'S', 'S'][index]}</span></div>
            ))}
          </div>
          <div className="chart-footnote"><span><i className="legend-dot" /> This week</span><span>Updated just now</span></div>
        </section>
        <section className="surface-card payment-card">
          <div className="card-heading"><div><h2>Payment methods</h2><p>Today’s collection</p></div><button className="icon-button subtle" aria-label="More payment options"><MoreHorizontal size={19} /></button></div>
          <div className="payment-total"><strong>₹48,290</strong><span>126 transactions</span></div>
          <div className="payment-bars">
            <div className="payment-bar"><span className="payment-label"><i className="pay-dot cash" />Cash</span><div className="progress"><i style={{ width: '42%' }} /></div><strong>42%</strong></div>
            <div className="payment-bar"><span className="payment-label"><i className="pay-dot upi" />UPI</span><div className="progress"><i style={{ width: '38%' }} /></div><strong>38%</strong></div>
            <div className="payment-bar"><span className="payment-label"><i className="pay-dot card" />Card</span><div className="progress"><i style={{ width: '20%' }} /></div><strong>20%</strong></div>
          </div>
          <button className="text-button" onClick={() => onNavigate('Reports')}>View payment report <ArrowRight size={15} /></button>
        </section>
      </div>
      <div className="dashboard-grid lower-grid">
        <section className="surface-card">
          <div className="card-heading"><div><h2>Recent orders</h2><p>Your latest transactions</p></div><button className="text-button" onClick={() => onNavigate('Orders')}>View all <ArrowRight size={15} /></button></div>
          <OrderTable orders={recentOrders.slice(0, 4)} compact />
        </section>
        <section className="surface-card best-sellers">
          <div className="card-heading"><div><h2>Top performers</h2><p>Best-selling menu items</p></div><button className="icon-button subtle" aria-label="More options"><MoreHorizontal size={19} /></button></div>
          {[
            { name: 'Hyderabadi Dum Biryani', sales: '48 sold', emoji: '🍛', amount: '₹18,480' },
            { name: 'Herb Roasted Chicken', sales: '36 sold', emoji: '🍗', amount: '₹15,300' },
            { name: 'Truffle Mushroom Toast', sales: '29 sold', emoji: '🍞', amount: '₹8,265' },
          ].map((item, index) => <div className="best-seller-row" key={item.name}><span className="rank">{String(index + 1).padStart(2, '0')}</span><span className={`best-seller-emoji art-${['biryani', 'chicken', 'toast'][index]}`}>{item.emoji}</span><span className="best-seller-name"><strong>{item.name}</strong><small>{item.sales}</small></span><strong className="best-seller-amount">{item.amount}</strong></div>)}
          <div className="stock-alert"><span className="alert-icon"><CircleAlert size={16} /></span><span><strong>Low stock alert</strong><small>Alphonso mango · 2.4 kg left</small></span><button aria-label="View inventory"><ChevronRight size={17} /></button></div>
        </section>
      </div>
    </div>
  )
}

function MetricCard({ title, value, change, positive, icon: Icon, detail }: { title: string; value: string; change: string; positive?: boolean; icon: LucideIcon; detail: string }) {
  return (
    <div className="metric-card">
      <div className="metric-top"><span>{title}</span><span className="metric-icon"><Icon size={17} /></span></div>
      <strong className="metric-value">{value}</strong>
      <div className="metric-foot"><span className={positive ? 'trend-positive' : 'trend-warning'}>{positive ? <ArrowUpRight size={14} /> : <CircleAlert size={13} />}{change}</span><small>{detail}</small></div>
    </div>
  )
}

function OrderTable({
  orders, compact = false, onRefund,
}: {
  orders: RecentInvoice[]
  compact?: boolean
  onRefund?: (invoice: RecentInvoice) => void
}) {
  return (
    <div className={`table-wrap ${compact ? 'compact-table' : ''}`}>
      <table className="data-table">
        <thead><tr><th>ORDER</th><th>CUSTOMER</th><th>TYPE</th><th>PAYMENT</th><th>AMOUNT</th><th>STATUS</th>{onRefund && <th>REFUND</th>}</tr></thead>
        <tbody>
          {orders.map((order) => <tr key={order.id}>
            <td><strong className="order-id">{order.id}</strong><small>{order.date ? `${formatDisplayDate(order.date)} · ` : ''}{order.time}</small></td>
            <td>{order.customer}</td><td>{order.type}</td><td><span className="method-chip">{order.method === 'UPI' ? <Smartphone size={13} /> : order.method === 'Card' ? <CreditCard size={13} /> : <Banknote size={13} />}{order.method}</span></td>
            <td><strong>{rupees(order.amount)}</strong></td><td><span className="status-pill paid"><i />{order.status}</span></td>
            {onRefund && <td>{(order.refundable_amount ?? 0) > 0 && order.invoice_id
              ? <button className="outline-button admin-edit-button" onClick={() => onRefund(order)}>Refund</button>
              : '—'}</td>}
          </tr>)}
          {orders.length === 0 && <tr><td colSpan={onRefund ? 7 : 6} className="table-empty">No orders match your search.</td></tr>}
        </tbody>
      </table>
    </div>
  )
}

function tableVisualStatus(status: string): { key: string; label: string } {
  if (status === 'available') return { key: 'available', label: 'Available' }
  if (status === 'bill_requested' || status === 'payment_due') {
    return { key: 'payment-pending', label: 'Payment pending' }
  }
  if (status === 'cleaning') return { key: 'cleaning', label: 'Cleaning' }
  return { key: 'in-service', label: 'In service' }
}

function TablesPage({ outletName, tables, onOpen, onOpenOrder, onMarkAvailable }: {
  outletName: string
  tables: ApiFloorTable[]
  onOpen: (tableId: string, slots?: TableSlot[]) => void
  onOpenOrder: (orderId: number) => void
  onMarkAvailable: (tableId: number) => void
}) {
  const [filter, setFilter] = useState('All')
  const [soloBill, setSoloBill] = useState(false)
  const [selectedSlotsByTable, setSelectedSlotsByTable] = useState<Record<number, TableSlot[]>>({})

  function toggleTableSlot(tableId: number, slot: TableSlot, checked: boolean) {
    setSelectedSlotsByTable((current) => {
      const existing = current[tableId] ?? []
      const next = checked
        ? TABLE_SLOTS.filter((item) => item === slot || existing.includes(item))
        : existing.filter((item) => item !== slot)
      return { ...current, [tableId]: next }
    })
  }

  const shown = tables.filter((item) => {
    const visual = tableVisualStatus(item.status).key
    if (filter === 'All') return true
    if (filter === 'Available') return visual === 'available'
    if (filter === 'In service') return visual === 'in-service'
    if (filter === 'Payment pending') return visual === 'payment-pending'
    return visual === 'cleaning'
  })
  const availableCount = tables.filter((table) => table.status === 'available').length
  const inServiceCount = tables.filter((table) => tableVisualStatus(table.status).key === 'in-service').length
  const paymentPendingCount = tables.filter((table) => tableVisualStatus(table.status).key === 'payment-pending').length
  const hallNames = Array.from(new Set(shown.map((item) => item.hall)))
  const showHallGroups = hallNames.length > 1

  const renderCard = (item: ApiFloorTable) => {
    const visual = tableVisualStatus(item.status)
    const statusClass = `floor-table floor-table-compact status-${visual.key}`
    const activeBills: ActiveTableBill[] = item.active_bills ?? []
    if (soloBill) {
      const configuredSlots = item.slots && item.slots.length > 0 ? item.slots : (['A', 'B', 'C', 'D'] as TableSlot[])
      const occupiedSlots = item.occupied_slots ?? []
      const hasFullOrder = Boolean(item.has_full_order)
      const picked = (selectedSlotsByTable[item.id] ?? []).filter(
        (slot) => configuredSlots.includes(slot) && !occupiedSlots.includes(slot),
      )
      const blocked = item.status === 'cleaning' || hasFullOrder
      return (
        <div key={item.id} className={`${statusClass} solo-table-card`}>
          <div className="solo-table-top">
            <span className="table-number">{item.name}</span>
            <span className="table-status-label">{hasFullOrder ? 'Full order' : visual.label}</span>
          </div>
          {activeBills.length > 0 && (
            <div className="active-bill-chips">
              {activeBills.map((bill) => (
                <button
                  key={bill.order_id}
                  type="button"
                  className="active-bill-chip"
                  onClick={() => onOpenOrder(bill.order_id)}
                >
                  Open {bill.label} · {bill.item_count} item{bill.item_count === 1 ? '' : 's'}
                </button>
              ))}
            </div>
          )}
          {item.status === 'cleaning' ? (
            <button type="button" className="solo-open-btn" onClick={() => onMarkAvailable(item.id)}>Mark ready</button>
          ) : !hasFullOrder && (
            <>
              <div className="solo-slot-row">
                {configuredSlots.map((slot) => {
                  const isBusy = occupiedSlots.includes(slot)
                  const isChecked = picked.includes(slot)
                  return (
                    <label
                      key={slot}
                      className={`solo-slot-chip ${isBusy ? 'busy' : ''} ${isChecked ? 'checked' : ''} ${blocked ? 'disabled' : ''}`}
                      title={isBusy ? `${item.name}${slot} is in service` : `Select ${item.name}${slot}`}
                    >
                      <input
                        type="checkbox"
                        checked={isChecked}
                        disabled={blocked || isBusy}
                        onChange={(event) => toggleTableSlot(item.id, slot, event.target.checked)}
                      />
                      <span>{slot}</span>
                    </label>
                  )
                })}
              </div>
              <button
                type="button"
                className="solo-open-btn"
                disabled={blocked || picked.length === 0}
                onClick={() => onOpen(String(item.id), picked)}
              >
                {picked.length > 0 ? `Bill ${item.name} (${picked.join(',')})` : 'Tick seats'}
              </button>
            </>
          )}
        </div>
      )
    }
    if (item.status === 'available') {
      return (
        <button
          type="button"
          key={item.id}
          className={`${statusClass} is-clickable`}
          onClick={() => onOpen(String(item.id), [])}
          aria-label={`Open ${item.name} in POS Billing`}
          title={`${item.name} · ${item.hall}`}
        >
          <span className="table-number">{item.name}</span>
          <span className="table-status-label">{visual.label}</span>
        </button>
      )
    }
    if (item.status === 'cleaning') {
      return (
        <button
          type="button"
          key={item.id}
          className={`${statusClass} is-clickable`}
          onClick={() => onMarkAvailable(item.id)}
          aria-label={`Mark ${item.name} available`}
          title={`Click to mark ${item.name} available`}
        >
          <span className="table-number">{item.name}</span>
          <span className="table-status-label">Cleaning · tap to ready</span>
        </button>
      )
    }
    if (activeBills.length === 1) {
      const bill = activeBills[0]
      return (
        <button
          type="button"
          key={item.id}
          className={`${statusClass} is-clickable`}
          onClick={() => onOpenOrder(bill.order_id)}
          aria-label={`View running order for ${item.name}`}
          title={`Click to view ${bill.label} (${bill.item_count} items)`}
        >
          <span className="table-number">{item.name}</span>
          <span className="table-status-label">{visual.label} · {bill.item_count} item{bill.item_count === 1 ? '' : 's'}</span>
        </button>
      )
    }
    if (activeBills.length > 1) {
      return (
        <div key={item.id} className={`${statusClass} multi-bill-card`}>
          <span className="table-number">{item.name}</span>
          <div className="active-bill-chips">
            {activeBills.map((bill) => (
              <button
                key={bill.order_id}
                type="button"
                className="active-bill-chip"
                onClick={() => onOpenOrder(bill.order_id)}
              >
                {bill.slots.join(',')} · {bill.item_count}
              </button>
            ))}
          </div>
        </div>
      )
    }
    return (
      <div
        key={item.id}
        className={statusClass}
        title={`${item.name} · ${item.hall} · ${visual.label}`}
      >
        <span className="table-number">{item.name}</span>
        <span className="table-status-label">{visual.label}</span>
      </div>
    )
  }

  return (
    <div className="content-page">
      <PageTitle
        eyebrow={outletName.toUpperCase()}
        title="Select table"
        description={soloBill
          ? 'Tick seats (A–E) on a table to open separate bills at the same time.'
          : `Showing tables for ${outletName}. Tap any available table to start billing.`}
      />
      <div className="table-stats">
        <StatChip label="Total" value={String(tables.length)} />
        <StatChip label="Available" value={String(availableCount)} tone="green" />
        <StatChip label="In service" value={String(inServiceCount)} tone="red" />
        <StatChip label="Payment pending" value={String(paymentPendingCount)} tone="blue" />
      </div>
      <section className="surface-card floor-card">
        <div className="floor-toolbar">
          <div><h2>{outletName} tables</h2><p>{tables.length} table{tables.length === 1 ? '' : 's'}</p></div>
          <div className="floor-actions">
            <label className={`solo-bill-toggle ${soloBill ? 'active' : ''}`}>
              <input
                type="checkbox"
                checked={soloBill}
                onChange={(event) => {
                  setSoloBill(event.target.checked)
                  if (!event.target.checked) setSelectedSlotsByTable({})
                }}
              />
              <span>Solo bill</span>
            </label>
            <div className="filter-tabs">
              {['All', 'Available', 'In service', 'Payment pending', 'Cleaning'].map((value) => (
                <button key={value} className={filter === value ? 'active' : ''} onClick={() => setFilter(value)}>{value}</button>
              ))}
            </div>
          </div>
        </div>
        {showHallGroups ? (
          <div className="hall-groups">
            {hallNames.map((hallName) => (
              <div className="hall-group" key={hallName}>
                <div className="hall-group-title">{hallName}</div>
                <div className={`table-grid ${soloBill ? 'solo-grid' : ''}`}>{shown.filter((item) => item.hall === hallName).map(renderCard)}</div>
              </div>
            ))}
          </div>
        ) : (
          <div className={`table-grid ${soloBill ? 'solo-grid' : ''}`}>{shown.map(renderCard)}</div>
        )}
        {tables.length === 0 && <div className="report-empty"><span className="report-empty-icon">🍽️</span><strong>No tables configured for {outletName}</strong><span>Add tables in Settings to begin dine-in service.</span></div>}
        <div className="floor-legend">
          <span><i className="legend-available" />Available</span>
          <span><i className="legend-service" />In service</span>
          <span><i className="legend-payment-pending" />Payment pending</span>
          <span><i className="legend-cleaning" />Cleaning</span>
        </div>
      </section>
    </div>
  )
}

function StatChip({ label, value, tone = '' }: { label: string; value: string; tone?: string }) {
  return <div className="stat-chip"><span className={`stat-bullet ${tone}`} /><span>{label}</span><strong>{value}</strong></div>
}

function KitchenPage({ tickets, onAdvance }: { tickets: ApiKot[]; onAdvance: (id: number) => void }) {
  const activeTickets = tickets.length
  const newTickets = tickets.filter((ticket) => ticket.status === 'pending').length
  const preparingTickets = tickets.filter((ticket) => ticket.status === 'preparing').length
  const readyTickets = tickets.filter((ticket) => ticket.status === 'ready').length
  const averageAge = tickets.length
    ? Math.round(tickets.reduce((total, ticket) => total + Math.max(0, Date.now() - new Date(ticket.created_at).getTime()), 0) / tickets.length / 60000)
    : 0
  return (
    <div className="kitchen-page">
      <div className="kitchen-header"><div><div className="eyebrow">LIVE KITCHEN · {activeTickets} ACTIVE TICKETS</div><h1>Kitchen display</h1><p>KOTs from SQL Server · <span className="live-dot" /> Connected</p></div><div className="kitchen-clock"><Clock3 size={17} /> {new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' })}</div></div>
      <div className="kitchen-summary"><div><span className="kitchen-count new" />New <strong>{newTickets}</strong></div><div><span className="kitchen-count preparing" />Preparing <strong>{preparingTickets}</strong></div><div><span className="kitchen-count ready" />Ready <strong>{readyTickets}</strong></div><div className="kitchen-average">Average ticket age <strong>{averageAge} min</strong></div></div>
      <div className="ticket-grid">{tickets.map((ticket) => {
        const label = ticket.status === 'pending' ? 'New' : ticket.status === 'preparing' ? 'Preparing' : 'Ready'
        const minutes = Math.max(0, Math.floor((Date.now() - new Date(ticket.created_at).getTime()) / 60000))
        return <article className={`ticket-card ticket-${ticket.status}`} key={ticket.id}>
          <div className="ticket-top"><div><span className="ticket-kot">{ticket.kot_no}</span><strong>{ticket.table}</strong></div><span className={`ticket-status ${ticket.status}`}><i />{label}</span></div>
          <div className="ticket-meta"><span><Clock3 size={14} /> {minutes} min ago</span><span>{ticket.order_type.replace('_', ' ')}</span></div>
          <div className="ticket-items">{ticket.items.map((item, index) => <div key={`${item.name}-${index}`}><span className="ticket-bullet" /><strong>{item.quantity} × {item.name}</strong>{item.note && <small>{item.note}</small>}</div>)}</div>
          <div className="ticket-note"><span>{ticket.kind.toUpperCase()} · ORDER {ticket.order_no}</span><p>{ticket.kind === 'cancel' ? 'Cancellation update' : 'Follow item notes for preparation.'}</p></div>
          <button className={`ticket-action ${ticket.status}`} onClick={() => onAdvance(ticket.id)}>{ticket.status === 'pending' ? 'Start preparing' : ticket.status === 'preparing' ? 'Mark as ready' : 'Mark served'}<ArrowRight size={15} /></button>
        </article>
      })}</div>
      {tickets.length === 0 && <div className="report-empty kitchen-empty"><span className="report-empty-icon">🍳</span><strong>No active kitchen tickets</strong><span>Tickets appear here when an order is sent from billing.</span></div>}
    </div>
  )
}

function OrdersPage({
  outletName, orders, search, onSearch, onRefund,
}: {
  outletName: string
  orders: RecentInvoice[]
  search: string
  onSearch: (value: string) => void
  onRefund: (invoice: RecentInvoice) => void
}) {
  const sales = orders.reduce((total, order) => total + order.amount, 0)
  const average = orders.length ? sales / orders.length : 0
  const paymentTypes = new Set(orders.map((order) => order.method).filter(Boolean)).size
  return (
    <div className="content-page">
      <PageTitle eyebrow={`SALES & TRANSACTIONS · ${outletName.toUpperCase()}`} title="Order history" description={`Invoices for ${outletName}.`} action={<button className="outline-button"><Printer size={15} /> Export <ChevronDown size={14} /></button>} />
      <div className="metric-grid compact-metrics"><MetricCard title="Invoices loaded" value={String(orders.length)} change="SQL Server" positive icon={ReceiptText} detail="Latest saved invoices" /><MetricCard title="Sales in list" value={rupees(sales)} change="Paid invoices" positive icon={Banknote} detail="Current results" /><MetricCard title="Avg. invoice" value={rupees(average)} change="Current results" icon={BarChart3} detail="Per invoice" /><MetricCard title="Payment types" value={String(paymentTypes)} change="Cash · UPI · card" icon={CreditCard} detail="In current results" /></div>
      <section className="surface-card order-history-card"><div className="order-history-tools"><div className="search-box history-search"><Search size={17} /><input value={search} onChange={(event) => onSearch(event.target.value)} placeholder="Search order, customer..." /></div><button className="outline-button"><Clock3 size={15} /> Today <ChevronDown size={14} /></button><button className="outline-button"><SlidersHorizontal size={15} /> Filters</button></div><OrderTable orders={orders} onRefund={onRefund} /></section>
    </div>
  )
}

function localBusinessDate() {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
}

function formatDisplayDate(iso: string) {
  if (!iso) return '—'
  const [year, month, day] = iso.split('-').map(Number)
  if (!year || !month || !day) return iso
  return new Date(year, month - 1, day).toLocaleDateString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })
}

function nextIsoDate(iso: string) {
  const [year, month, day] = iso.split('-').map(Number)
  if (!year || !month || !day) return iso
  const next = new Date(year, month - 1, day + 1)
  return `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, '0')}-${String(next.getDate()).padStart(2, '0')}`
}

function DayEndPage({
  outletName,
  permissions,
  billingDate,
  currentDate,
  onDayEnded,
}: {
  outletName: string
  permissions: AppPermission[]
  billingDate: string
  currentDate: string
  onDayEnded: (nextBillingDate: string) => void
}) {
  const [businessDate, setBusinessDate] = useState(billingDate)
  const [data, setData] = useState<DayEndData | null>(null)
  const [openingCash, setOpeningCash] = useState('0.00')
  const [actualCash, setActualCash] = useState('')
  const [varianceReason, setVarianceReason] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [error, setError] = useState('')
  const canClose = hasPermission(permissions, 'shift') || hasPermission(permissions, 'day_close_approve')
  const canPrepare = hasPermission(permissions, 'shift')
  const canApprove = hasPermission(permissions, 'day_close_approve')
  const report = data?.report
  const closing = data?.closing
  const expectedCash = report
    ? Number(openingCash || 0) + Number(report.cash_sales) - Number(report.cash_refunds)
    : 0
  const variance = Number(actualCash || 0) - expectedCash
  const nextDate = nextIsoDate(billingDate)

  useEffect(() => {
    setBusinessDate(billingDate)
  }, [billingDate])

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    posApi.dayEnd(businessDate)
      .then((result) => {
        if (!active) return
        setData(result)
        const saved = result.closing
        setOpeningCash(saved?.opening_cash ?? result.report.opening_cash)
        setActualCash(saved?.actual_cash ?? '')
        setVarianceReason(saved?.variance_reason ?? '')
      })
      .catch((cause: unknown) => {
        if (active) setError(errorMessage(cause))
      })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [businessDate])

  async function confirmDayEnd() {
    setSaving(true)
    setError('')
    try {
      const result = await posApi.closeDayEnd(billingDate)
      setData(result)
      setConfirmOpen(false)
      onDayEnded(result.billing_date ?? nextDate)
    } catch (cause: unknown) {
      setError(errorMessage(cause))
      setConfirmOpen(false)
    } finally {
      setSaving(false)
    }
  }

  async function prepare(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSaving(true)
    setError('')
    try {
      setData(await posApi.prepareDayEnd({
        business_date: businessDate,
        opening_cash: openingCash,
        actual_cash: actualCash,
        variance_reason: varianceReason.trim(),
      }))
    } catch (cause: unknown) {
      setError(errorMessage(cause))
    } finally {
      setSaving(false)
    }
  }

  async function approve() {
    setSaving(true)
    setError('')
    try {
      const result = await posApi.approveDayEnd(businessDate)
      setData(result)
      if (result.billing_date && result.billing_date !== billingDate) {
        onDayEnded(result.billing_date)
      }
    } catch (cause: unknown) {
      setError(errorMessage(cause))
    } finally {
      setSaving(false)
    }
  }

  return <div className="content-page day-end-page">
    <PageTitle
      eyebrow={`DAY END · ${outletName.toUpperCase()}`}
      title="Day End"
      description={`Close billing date ${formatDisplayDate(billingDate)} for ${outletName} and move to the next billing date.`}
      action={<button className="outline-button" disabled={!data} onClick={() => window.print()}><Printer size={15} /> Print report</button>}
    />
    <section className="surface-card day-end-cta-card">
      <div className="day-end-dates-summary">
        <div>
          <small>CURRENT DATE</small>
          <strong>{formatDisplayDate(currentDate)}</strong>
        </div>
        <div>
          <small>BILLING DATE</small>
          <strong>{formatDisplayDate(billingDate)}</strong>
        </div>
        <div>
          <small>NEXT BILLING DATE</small>
          <strong>{formatDisplayDate(nextDate)}</strong>
        </div>
      </div>
      <div className="day-end-cta-actions">
        {report && report.open_orders > 0 && (
          <span className="day-end-warning">Close {report.open_orders} pending order{report.open_orders === 1 ? '' : 's'} before Day End.</span>
        )}
        <button
          type="button"
          className="primary-button day-end-button"
          disabled={loading || saving || !canClose || (report ? report.open_orders > 0 : false) || closing?.status === 'closed'}
          onClick={() => setConfirmOpen(true)}
        >
          <Banknote size={17} /> Day End
        </button>
      </div>
    </section>

    {error && <div className="day-end-error" role="alert">{error}</div>}
    {loading || !report ? <section className="surface-card report-empty"><strong>{loading ? 'Loading day-end data…' : 'Day-end data unavailable'}</strong><span>{loading ? 'Reading actual invoices, payments, and open orders.' : 'Check the API connection and try again.'}</span></section> : <>
      <div className="metric-grid compact-metrics">
        <MetricCard title="Recorded invoices" value={String(report.invoices)} change={formatDisplayDate(businessDate)} icon={ReceiptText} detail={outletName} />
        <MetricCard title="Gross sales" value={rupees(Number(report.grand_total))} change="Paid invoice totals" positive icon={Banknote} detail="Before refunds" />
        <MetricCard title="Net sales" value={rupees(Number(report.net_sales))} change={`Refunds ${rupees(Number(report.refunds))}`} icon={BarChart3} detail="Sales less recorded refunds" />
        <MetricCard title="Open orders" value={String(report.open_orders)} change={`${report.open_tables} open tables`} icon={Clock3} detail="Must be 0 for Day End" />
      </div>

      <details className="surface-card day-end-advanced">
        <summary>Detailed cash count & previous dates</summary>
        <div className="day-end-date">
          <label>View date <input type="date" value={businessDate} max={billingDate > currentDate ? billingDate : currentDate} onChange={(event) => {
            setData(null)
            setLoading(true)
            setError('')
            setBusinessDate(event.target.value)
          }} /></label>
          <span className={`status-pill ${closing?.status === 'closed' ? 'paid' : closing ? 'inactive' : 'warning'}`}><i />{closing?.status === 'closed' ? 'Day closed & locked' : closing ? 'Awaiting manager approval' : 'Day open'}</span>
        </div>
        <div className="day-end-grid">
          <section className="surface-card day-end-card">
            <div className="card-heading"><div><h2>Open bills & floor check</h2><p>Resolve these before closing.</p></div></div>
            <dl className="day-end-list">
              <div><dt>Unpaid bills</dt><dd>{report.unpaid_bills}</dd></div>
              <div><dt>Outstanding balance</dt><dd>{rupees(Number(report.outstanding_balance))}</dd></div>
              <div><dt>Open tables</dt><dd>{report.open_tables}</dd></div>
              <div><dt>Pending orders</dt><dd>{report.open_orders}</dd></div>
              <div><dt>Cancelled bills</dt><dd>{report.cancelled_bills}</dd></div>
            </dl>
          </section>
          <section className="surface-card day-end-card">
            <div className="card-heading"><div><h2>Payment reconciliation</h2><p>Totals from invoice payments and credit notes.</p></div></div>
            <dl className="day-end-list">
              {Object.entries(report.by_method).map(([method, amount]) => <div key={method}><dt>{method.toUpperCase()} received</dt><dd>{rupees(Number(amount))}</dd></div>)}
              {Object.entries(report.refunds_by_method).map(([method, amount]) => <div key={`refund-${method}`}><dt>{method.toUpperCase()} refunded</dt><dd>−{rupees(Number(amount))}</dd></div>)}
              {Object.keys(report.by_method).length === 0 && <div><dt>Payments</dt><dd>No payments recorded</dd></div>}
            </dl>
          </section>
          <section className="surface-card day-end-card day-end-count">
            <div className="card-heading"><div><h2>Cash count & variance</h2><p>Optional manual reconciliation.</p></div></div>
            <dl className="day-end-list">
              <div><dt>Opening cash float</dt><dd>{rupees(Number(openingCash || 0))}</dd></div>
              <div><dt>Cash sales</dt><dd>{rupees(Number(report.cash_sales))}</dd></div>
              <div><dt>Cash refunds</dt><dd>−{rupees(Number(report.cash_refunds))}</dd></div>
              <div><dt>Expected drawer cash</dt><dd>{rupees(expectedCash)}</dd></div>
            </dl>
            {!closing && canPrepare && <form className="day-end-form" onSubmit={(event) => void prepare(event)}>
              <label>Opening float (₹)<input required type="number" min="0" step="0.01" value={openingCash} onChange={(event) => setOpeningCash(event.target.value)} /></label>
              <label>Actual cash counted (₹)<input required type="number" min="0" step="0.01" value={actualCash} onChange={(event) => setActualCash(event.target.value)} /></label>
              <label>Variance reason {variance !== 0 && <strong>required</strong>}<textarea maxLength={200} required={variance !== 0} value={varianceReason} onChange={(event) => setVarianceReason(event.target.value)} placeholder="Explain any shortage or excess" /></label>
              <div className="day-end-variance">Current variance: <strong>{rupees(variance)}</strong></div>
              <button className="primary-button" disabled={saving || report.open_orders > 0}>{saving ? 'Saving…' : 'Prepare closing for approval'}</button>
            </form>}
            {closing?.status === 'draft' && canApprove && <div className="day-end-approval">
              <button className="primary-button" disabled={saving || report.open_orders > 0} onClick={() => void approve()}>{saving ? 'Approving…' : 'Approve & close business date'}</button>
            </div>}
          </section>
        </div>
      </details>
    </>}

    {confirmOpen && (
      <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !saving) setConfirmOpen(false) }}>
        <section className="payment-modal confirm-modal" role="dialog" aria-modal="true" aria-labelledby="day-end-confirm-title">
          <div className="modal-top">
            <span className="payment-symbol"><Banknote size={20} /></span>
            <button className="icon-button" onClick={() => setConfirmOpen(false)} aria-label="Close" disabled={saving}><X size={19} /></button>
          </div>
          <div className="modal-title">
            <div className="eyebrow">CONFIRM DAY END · {outletName.toUpperCase()}</div>
            <h2 id="day-end-confirm-title">Complete Day End?</h2>
            <p>
              Close billing date <strong>{formatDisplayDate(billingDate)}</strong> and change the billing date to <strong>{formatDisplayDate(nextDate)}</strong>?
            </p>
          </div>
          <div className="confirm-modal-actions">
            <button type="button" className="outline-button" disabled={saving} onClick={() => setConfirmOpen(false)}>No</button>
            <button type="button" className="primary-button" disabled={saving} onClick={() => void confirmDayEnd()}>
              {saving ? 'Closing…' : 'Yes'}
            </button>
          </div>
        </section>
      </div>
    )}
  </div>
}

function ReportsPage({ outletName, orders }: { outletName: string; orders: RecentInvoice[] }) {
  const sales = orders.reduce((total, order) => total + order.amount, 0)
  const average = orders.length ? sales / orders.length : 0
  const paymentTypes = new Set(orders.map((order) => order.method).filter(Boolean)).size
  const [cancellations, setCancellations] = useState<CancellationRecord[]>([])
  const [cancellationReport, setCancellationReport] = useState<Awaited<ReturnType<typeof posApi.cancellationReport>> | null>(null)
  const [cancellationError, setCancellationError] = useState('')
  useEffect(() => {
    let active = true
    Promise.all([posApi.cancellations(), posApi.cancellationReport(localBusinessDate())])
      .then(([history, report]) => {
        if (!active) return
        setCancellations(history)
        setCancellationReport(report)
      })
      .catch((error: unknown) => {
        if (active) setCancellationError(errorMessage(error))
      })
    return () => { active = false }
  }, [])
  return <div className="content-page">
    <PageTitle eyebrow={`INSIGHTS & ANALYTICS · ${outletName.toUpperCase()}`} title="Sales report" description={`Live summary of paid invoices for ${outletName}.`} />
    <div className="metric-grid compact-metrics">
      <MetricCard title="Invoices" value={String(orders.length)} change="SQL Server" positive icon={ReceiptText} detail={outletName} />
      <MetricCard title="Gross sales" value={rupees(sales)} change="Paid invoices" positive icon={Banknote} detail="Current report range" />
      <MetricCard title="Average invoice" value={rupees(average)} change="Per invoice" icon={BarChart3} detail="Current report range" />
      <MetricCard title="Payment types" value={String(paymentTypes)} change="Cash · UPI · card" icon={CreditCard} detail="In current results" />
    </div>
    <section className="surface-card order-history-card"><div className="card-heading"><div><h2>Paid invoices · {outletName}</h2><p>Most recent transactions</p></div></div><OrderTable orders={orders} /></section>
    <section className="surface-card order-history-card">
      <div className="card-heading"><div><h2>Bill cancellations · cashier-wise</h2><p>Manager-approved cancellations for {cancellationReport?.date ?? 'today'}</p></div></div>
      {cancellationError ? <p className="report-error">{cancellationError}</p> : <>
        <div className="cancellation-summary">
          <strong>{cancellationReport?.total ?? 0} cancellations</strong>
          {(cancellationReport?.cashiers ?? []).map((cashier) => (
            <span key={cashier.cashier}>{cashier.cashier}: {cashier.cancellations}</span>
          ))}
        </div>
        <div className="table-wrap"><table className="data-table">
          <thead><tr><th>BILL</th><th>CASHIER</th><th>APPROVED BY</th><th>REASON</th><th>TIME</th></tr></thead>
          <tbody>{cancellations.map((entry) => <tr key={`${entry.order_no}-${entry.at}`}>
            <td><strong>{entry.order_no}</strong></td><td>{entry.cashier}</td><td>{entry.approved_by}</td>
            <td>{entry.reason}</td><td>{new Date(entry.at).toLocaleString('en-IN')}</td>
          </tr>)}
          {!cancellations.length && <tr><td className="table-empty" colSpan={5}>No cancelled bills recorded.</td></tr>}</tbody>
        </table></div>
      </>}
    </section>
  </div>
}

function RefundModal({
  invoice, onClose, onSubmit,
}: {
  invoice: RecentInvoice
  onClose: () => void
  onSubmit: (payload: {
    amount: string
    method: 'cash' | 'upi' | 'card' | 'bank'
    reason: string
    manager_username: string
    manager_password: string
  }) => Promise<void>
}) {
  const [amount, setAmount] = useState('')
  const [method, setMethod] = useState<'cash' | 'upi' | 'card' | 'bank'>('cash')
  const [reason, setReason] = useState('')
  const [managerUsername, setManagerUsername] = useState('')
  const [managerPassword, setManagerPassword] = useState('')
  const [saving, setSaving] = useState(false)
  const maximum = invoice.refundable_amount ?? 0
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSaving(true)
    await onSubmit({
      amount,
      method,
      reason: reason.trim(),
      manager_username: managerUsername.trim(),
      manager_password: managerPassword,
    })
    setSaving(false)
  }
  return <div className="modal-backdrop" onMouseDown={(event) => {
    if (event.target === event.currentTarget && !saving) onClose()
  }}>
    <section className="payment-modal workflow-modal" role="dialog" aria-modal="true" aria-labelledby="refund-title">
      <div className="modal-top">
        <span className="payment-symbol"><Banknote size={20} /></span>
        <button className="icon-button" type="button" onClick={onClose} aria-label="Close refund" disabled={saving}><X size={19} /></button>
      </div>
      <div className="modal-title">
        <div className="eyebrow">PARTIAL REFUND · ORIGINAL BILL {invoice.id}</div>
        <h2 id="refund-title">Record refund</h2>
        <p>Original invoice stays unchanged. Remaining refundable amount: <strong>{rupees(maximum)}</strong>.</p>
      </div>
      <form className="workflow-form" onSubmit={(event) => void submit(event)}>
        <label>Refund amount (₹)<input required type="number" min="0.01" max={maximum} step="0.01" value={amount} onChange={(event) => setAmount(event.target.value)} /></label>
        <label>Refund payment method<select value={method} onChange={(event) => setMethod(event.target.value as typeof method)}>
          <option value="cash">Cash</option><option value="upi">UPI</option><option value="card">Card</option><option value="bank">Bank</option>
        </select></label>
        <label>Reason<textarea required maxLength={200} value={reason} onChange={(event) => setReason(event.target.value)} /></label>
        <div className="approval-fields"><strong>Manager approval</strong>
          <label>Manager username<input required autoComplete="username" value={managerUsername} onChange={(event) => setManagerUsername(event.target.value)} /></label>
          <label>Manager password<input required type="password" autoComplete="current-password" value={managerPassword} onChange={(event) => setManagerPassword(event.target.value)} /></label>
        </div>
        <div className="confirm-modal-actions">
          <button type="button" className="outline-button" disabled={saving} onClick={onClose}>Back</button>
          <button type="submit" className="primary-button" disabled={saving || maximum <= 0}>{saving ? 'Saving…' : 'Approve & record refund'}</button>
        </div>
      </form>
    </section>
  </div>
}

function CancellationModal({
  onClose, onSubmit,
}: {
  onClose: () => void
  onSubmit: (payload: { reason: string; manager_username: string; manager_password: string }) => Promise<void>
}) {
  const [reason, setReason] = useState('')
  const [managerUsername, setManagerUsername] = useState('')
  const [managerPassword, setManagerPassword] = useState('')
  const [saving, setSaving] = useState(false)
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSaving(true)
    await onSubmit({
      reason: reason.trim(),
      manager_username: managerUsername.trim(),
      manager_password: managerPassword,
    })
    setSaving(false)
  }
  return <div className="modal-backdrop" onMouseDown={(event) => {
    if (event.target === event.currentTarget && !saving) onClose()
  }}>
    <section className="payment-modal workflow-modal" role="dialog" aria-modal="true" aria-labelledby="cancel-bill-title">
      <div className="modal-top">
        <span className="payment-symbol"><CircleAlert size={20} /></span>
        <button className="icon-button" type="button" onClick={onClose} aria-label="Close cancellation" disabled={saving}><X size={19} /></button>
      </div>
      <div className="modal-title"><div className="eyebrow">CANCEL UNPAID BILL</div><h2 id="cancel-bill-title">Manager approval required</h2><p>This bill will remain in history; a cancellation record and reason will be saved.</p></div>
      <form className="workflow-form" onSubmit={(event) => void submit(event)}>
        <label>Cancellation reason<textarea required maxLength={200} value={reason} onChange={(event) => setReason(event.target.value)} /></label>
        <div className="approval-fields"><strong>Manager approval</strong>
          <label>Manager username<input required autoComplete="username" value={managerUsername} onChange={(event) => setManagerUsername(event.target.value)} /></label>
          <label>Manager password<input required type="password" autoComplete="current-password" value={managerPassword} onChange={(event) => setManagerPassword(event.target.value)} /></label>
        </div>
        <div className="confirm-modal-actions">
          <button type="button" className="outline-button" disabled={saving} onClick={onClose}>Keep bill</button>
          <button type="submit" className="primary-button" disabled={saving}>{saving ? 'Cancelling…' : 'Approve & cancel bill'}</button>
        </div>
      </form>
    </section>
  </div>
}

function ManagementPage({
  page, onNotify, setup, onRefresh,
}: {
  page: Page
  onNotify: (message: string) => void
  setup: AdminSetup | null
  onRefresh: () => Promise<void>
}) {
  const details: Record<Exclude<Page, 'Dashboard' | 'POS Billing' | 'Tables' | 'Kitchen Display' | 'Orders' | 'Day End'>, { eyebrow: string; title: string; description: string; action: string }> = {
    Menu: { eyebrow: 'MENU & CATALOG', title: 'A menu worth coming back for.', description: 'Manage dishes, categories, availability, and pricing.', action: 'Add menu item' },
    Inventory: { eyebrow: 'STOCK & SUPPLIERS', title: 'Know what’s in the kitchen.', description: 'Keep ingredients fresh and your stock levels in check.', action: 'Record stock' },
    Customers: { eyebrow: 'GUEST RELATIONSHIPS', title: 'Make every visit personal.', description: 'Get to know your regulars and reward their loyalty.', action: 'Add customer' },
    Staff: { eyebrow: 'PEOPLE & PERMISSIONS', title: 'Your team makes the magic.', description: 'Manage staff, roles, shifts, and permissions.', action: 'Invite staff' },
    Reports: { eyebrow: 'INSIGHTS & ANALYTICS', title: 'The numbers behind the flavor.', description: 'Understand sales, tax, items, and team performance.', action: 'Export report' },
    Expenses: { eyebrow: 'COST MANAGEMENT', title: 'Every rupee, accounted for.', description: 'Track operating expenses and protect your margins.', action: 'Add expense' },
    Settings: { eyebrow: 'PREFERENCES & CONFIGURATION', title: 'Make it yours.', description: 'Configure your restaurant, billing, and connected devices.', action: 'Save changes' },
  }
  const config = details[page as keyof typeof details]
  const isSetupPage = page === 'Menu' || page === 'Staff' || page === 'Settings'
  return (
    <div className="content-page">
      <PageTitle
        eyebrow={config.eyebrow}
        title={config.title}
        description={config.description}
        action={!isSetupPage ? <button className="primary-button" onClick={() => onNotify(`${config.action} flow opened`)}><Plus size={16} /> {config.action}</button> : undefined}
      />
      {page === 'Menu' && setup ? <MenuManagement setup={setup} onNotify={onNotify} onRefresh={onRefresh} />
        : page === 'Settings' && setup ? <SettingsManagement setup={setup} onNotify={onNotify} onRefresh={onRefresh} />
          : page === 'Staff' && setup ? <StaffManagement users={setup.users} onNotify={onNotify} onRefresh={onRefresh} />
            : page === 'Inventory' ? <InventoryManagement />
              : isSetupPage ? <div className="surface-card report-empty"><span className="report-empty-icon">⚙️</span><strong>Loading setup data</strong><span>Configuration is read from the restaurant database.</span></div>
                : <GenericManagement page={page} />}
    </div>
  )
}

type MenuDraft = {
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
}

const emptyMenuDraft = (categoryId = 0): MenuDraft => ({
  sku: '', name: '', category_id: categoryId, dine_price: '', parcel_price: '', veg: true, available: true,
  gst_applicable: true, cgst_rate: '2.5', sgst_rate: '2.5', container_charge: '0',
  service_charge: '0', tax_inclusive: false, kitchen_id: null,
})

function AdminField({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="admin-field"><span>{label}</span>{children}</label>
}

function MenuManagement({ setup, onNotify, onRefresh }: {
  setup: AdminSetup
  onNotify: (message: string) => void
  onRefresh: () => Promise<void>
}) {
  const [draft, setDraft] = useState<MenuDraft>(emptyMenuDraft(setup.categories[0]?.id ?? 0))
  const [formOpen, setFormOpen] = useState(false)
  const [categoryName, setCategoryName] = useState('')
  const [categoryKitchenId, setCategoryKitchenId] = useState('')
  const [categoryParentId, setCategoryParentId] = useState('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    setDraft(emptyMenuDraft(setup.categories[0]?.id ?? 0))
    setFormOpen(false)
  }, [setup.outlet_id])

  async function saveItem(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSaving(true)
    try {
      await posApi.saveMenuItem({
        ...draft,
        category_id: Number(draft.category_id),
        kitchen_id: draft.kitchen_id,
      })
      await onRefresh()
      onNotify(draft.id ? 'Menu item updated' : 'Menu item added')
      setDraft(emptyMenuDraft(setup.categories[0]?.id ?? 0))
      setFormOpen(false)
    } catch (error: unknown) {
      onNotify(`Could not save menu item: ${errorMessage(error)}`)
    } finally {
      setSaving(false)
    }
  }

  async function saveCategory(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      await posApi.createCategory({
        name: categoryName.trim(),
        kitchen_id: categoryKitchenId ? Number(categoryKitchenId) : null,
        parent_id: categoryParentId ? Number(categoryParentId) : null,
      })
      await onRefresh()
      setCategoryName('')
      setCategoryKitchenId('')
      setCategoryParentId('')
      onNotify('Menu category created')
    } catch (error: unknown) {
      onNotify(`Could not create category: ${errorMessage(error)}`)
    }
  }

  const mainCategories = setup.categories.filter((item) => item.parent_id === null)
  const selectedCategory = setup.categories.find((item) => item.id === draft.category_id)
  const selectedMainId = selectedCategory?.parent_id ?? selectedCategory?.id ?? 0
  const subCategories = setup.categories.filter((item) => item.parent_id === selectedMainId)

  return (
    <>
      <div className="menu-management-actions">
        <p>Menu IDs are generated by SQL Server. Food codes start with the first three letters and can be edited.</p>
        <button className="primary-button" onClick={() => {
          setDraft(emptyMenuDraft(setup.categories[0]?.id ?? 0))
          setFormOpen((open) => !open)
        }}><Plus size={16} />{formOpen ? 'Close form' : 'Add Menu'}</button>
      </div>
      {formOpen && <div className="admin-grid">
        <section className="surface-card admin-card">
          <div className="admin-card-heading"><div><h2>{draft.id ? 'Edit menu item' : 'Add menu item'}</h2><p>Set category, price, tax, availability, and kitchen routing.</p></div></div>
          <form className="admin-form" onSubmit={(event) => void saveItem(event)}>
            <div className="admin-form-grid">
              <AdminField label={`ID · ${draft.id ? draft.id : 'auto-generated on save'}`}><input readOnly value={draft.id ?? 'Generated by SQL Server'} /></AdminField>
              <AdminField label="Item name"><input required maxLength={120} value={draft.name} onChange={(event) => {
                const name = event.target.value
                const code = name.normalize('NFD').replace(/[^a-zA-Z]/g, '').slice(0, 3).toUpperCase()
                setDraft({ ...draft, name, sku: code })
              }} /></AdminField>
              <AdminField label="Food code · editable"><input required maxLength={40} value={draft.sku} onChange={(event) => setDraft({ ...draft, sku: event.target.value })} /></AdminField>
              <AdminField label="Main category"><select required value={selectedMainId || ''} onChange={(event) => {
                const mainId = Number(event.target.value)
                const firstSubcategory = setup.categories.find((item) => item.parent_id === mainId)
                setDraft({ ...draft, category_id: firstSubcategory?.id ?? mainId })
              }}><option value="" disabled>Select main category</option>{mainCategories.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></AdminField>
              <AdminField label="Subcategory"><select required value={subCategories.length ? draft.category_id : ''} disabled={!subCategories.length} onChange={(event) => setDraft({ ...draft, category_id: Number(event.target.value) })}>
                {subCategories.length ? <>
                  <option value={selectedMainId}>No subcategory</option>
                  {subCategories.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                </> : <option value="">No subcategories</option>}
              </select></AdminField>
              <AdminField label="Dine-in rate (₹)"><input required type="number" min="0.01" step="0.01" value={draft.dine_price} onChange={(event) => setDraft({ ...draft, dine_price: event.target.value })} /></AdminField>
              <AdminField label="Parcel / delivery rate (₹)"><input required type="number" min="0.01" step="0.01" value={draft.parcel_price} onChange={(event) => setDraft({ ...draft, parcel_price: event.target.value })} /></AdminField>
              <AdminField label="CGST (%)"><input type="number" min="0" max="100" step="0.01" value={draft.cgst_rate} onChange={(event) => setDraft({ ...draft, cgst_rate: event.target.value })} /></AdminField>
              <AdminField label="SGST (%)"><input type="number" min="0" max="100" step="0.01" value={draft.sgst_rate} onChange={(event) => setDraft({ ...draft, sgst_rate: event.target.value })} /></AdminField>
              <AdminField label="Container charge (₹)"><input type="number" min="0" step="0.01" value={draft.container_charge} onChange={(event) => setDraft({ ...draft, container_charge: event.target.value })} /></AdminField>
              <AdminField label="Item service charge (₹)"><input type="number" min="0" step="0.01" value={draft.service_charge} onChange={(event) => setDraft({ ...draft, service_charge: event.target.value })} /></AdminField>
              <AdminField label="Kitchen"><select value={draft.kitchen_id ?? ''} onChange={(event) => setDraft({ ...draft, kitchen_id: event.target.value ? Number(event.target.value) : null })}><option value="">Use category routing</option>{setup.kitchens.map((kitchen) => <option key={kitchen.id} value={kitchen.id}>{kitchen.name}</option>)}</select></AdminField>
            </div>
            <div className="admin-check-row">
              <label><input type="checkbox" checked={draft.veg} onChange={(event) => setDraft({ ...draft, veg: event.target.checked })} /> Vegetarian</label>
              <label><input type="checkbox" checked={draft.available} onChange={(event) => setDraft({ ...draft, available: event.target.checked })} /> Available for billing</label>
              <label><input type="checkbox" checked={draft.gst_applicable} onChange={(event) => setDraft({ ...draft, gst_applicable: event.target.checked })} /> Tax applies</label>
              <label><input type="checkbox" checked={draft.tax_inclusive} onChange={(event) => setDraft({ ...draft, tax_inclusive: event.target.checked })} /> Price includes tax</label>
            </div>
            <div className="admin-form-actions"><button className="primary-button" type="submit" disabled={saving || !setup.categories.length}>{saving ? 'Saving…' : draft.id ? 'Update item' : 'Add item'}</button>{draft.id && <button className="outline-button" type="button" onClick={() => setDraft(emptyMenuDraft(setup.categories[0]?.id ?? 0))}>Cancel edit</button>}</div>
          </form>
        </section>
        <section className="surface-card admin-card">
          <div className="admin-card-heading"><div><h2>Create a category</h2><p>Optionally route its KOTs to a kitchen station.</p></div></div>
          <form className="admin-form" onSubmit={(event) => void saveCategory(event)}>
            <AdminField label="Category name"><input required maxLength={80} value={categoryName} onChange={(event) => setCategoryName(event.target.value)} /></AdminField>
            <AdminField label="Main category"><select value={categoryParentId} onChange={(event) => setCategoryParentId(event.target.value)}><option value="">Create main category</option>{mainCategories.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></AdminField>
            <AdminField label="Kitchen routing"><select value={categoryKitchenId} onChange={(event) => setCategoryKitchenId(event.target.value)}><option value="">No default kitchen</option>{setup.kitchens.map((kitchen) => <option key={kitchen.id} value={kitchen.id}>{kitchen.name}</option>)}</select></AdminField>
            <div className="admin-form-actions"><button className="primary-button" type="submit">Add category</button></div>
          </form>
        </section>
      </div>}
      <section className="surface-card admin-card admin-list-card">
        <div className="admin-card-heading"><div><h2>Menu items</h2><p>{setup.menu_items.length} saved in SQL Server</p></div><button className="outline-button" onClick={() => void onRefresh()}>Sync menu</button></div>
        <div className="table-wrap"><table className="data-table">
          <thead><tr><th>ID / ITEM</th><th>CATEGORY</th><th>DINE / PARCEL</th><th>GST</th><th>STATUS</th><th></th></tr></thead>
          <tbody>{setup.menu_items.map((item) => <tr key={item.id}>
            <td><strong>#{item.id} · {item.name}</strong><small>{item.sku}</small></td><td>{item.category}</td><td>{rupees(Number(item.dine_price))} / {rupees(Number(item.parcel_price))}</td>
            <td>{item.gst_applicable ? `${item.gst_rate}%` : 'No tax'}</td>
            <td><span className={`status-pill ${item.available ? 'paid' : 'inactive'}`}><i />{item.available ? 'Available' : 'Unavailable'}</span></td>
            <td><button className="outline-button admin-edit-button" onClick={() => {
              setDraft({
                id: item.id, sku: item.sku, name: item.name, category_id: item.category_id,
                dine_price: item.dine_price, parcel_price: item.parcel_price,
                veg: item.veg, available: item.available, cgst_rate: item.cgst_rate,
                sgst_rate: item.sgst_rate, container_charge: item.container_charge,
                service_charge: item.service_charge, gst_applicable: item.gst_applicable,
                tax_inclusive: item.tax_inclusive, kitchen_id: item.kitchen_id,
              })
              setFormOpen(true)
            }}>Edit</button></td>
          </tr>)}
          {setup.menu_items.length === 0 && <tr><td className="table-empty" colSpan={6}>No menu items configured yet.</td></tr>}</tbody>
        </table></div>
      </section>
    </>
  )
}

const permissionOptions: Array<{ value: AppPermission; label: string }> = [
  { value: 'pos', label: 'Billing & POS' },
  { value: 'reports', label: 'Reports' },
  { value: 'menu', label: 'Menu' },
  { value: 'inventory', label: 'Inventory' },
  { value: 'customers', label: 'Customers' },
  { value: 'staff', label: 'Staff access' },
  { value: 'settings', label: 'Restaurant settings' },
  { value: 'kds', label: 'Kitchen display' },
  { value: 'shift', label: 'Cashier shifts & day-end' },
  { value: 'day_close_approve', label: 'Approve day-end close' },
  { value: '*', label: 'Full access' },
]

function PermissionPicker({ value, onChange }: { value: AppPermission[]; onChange: (value: AppPermission[]) => void }) {
  function toggle(permission: AppPermission, checked: boolean) {
    if (permission === '*') {
      onChange(checked ? ['*'] : [])
      return
    }
    const selected = value.filter((item) => item !== '*')
    onChange(checked ? [...selected, permission] : selected.filter((item) => item !== permission))
  }
  return <div className="admin-permissions">{permissionOptions.map((option) => (
    <label key={option.value}><input type="checkbox" checked={value.includes(option.value)} onChange={(event) => toggle(option.value, event.target.checked)} />{option.label}</label>
  ))}</div>
}

function StaffManagement({ users, onNotify, onRefresh }: {
  users: SetupUser[]
  onNotify: (message: string) => void
  onRefresh: () => Promise<void>
}) {
  const [username, setUsername] = useState('')
  const [fullName, setFullName] = useState('')
  const [password, setPassword] = useState('')
  const [access, setAccess] = useState<AppPermission[]>(['pos'])
  const [saving, setSaving] = useState(false)

  async function invite(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSaving(true)
    try {
      await posApi.createUser({ username: username.trim(), full_name: fullName.trim(), password, permissions: access })
      await onRefresh()
      setUsername('')
      setFullName('')
      setPassword('')
      setAccess(['pos'])
      onNotify('Staff account created')
    } catch (error: unknown) {
      onNotify(`Could not create user: ${errorMessage(error)}`)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="admin-grid">
      <section className="surface-card admin-card">
        <div className="admin-card-heading"><div><h2>Create a staff login</h2><p>Permissions are enforced by the API, not only hidden in the interface.</p></div></div>
        <form className="admin-form" onSubmit={(event) => void invite(event)}>
          <div className="admin-form-grid">
            <AdminField label="Full name"><input required maxLength={100} value={fullName} onChange={(event) => setFullName(event.target.value)} /></AdminField>
            <AdminField label="Username"><input required maxLength={50} autoComplete="off" value={username} onChange={(event) => setUsername(event.target.value)} /></AdminField>
            <AdminField label="Temporary password"><input required type="password" minLength={8} autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} /></AdminField>
          </div>
          <div className="admin-permission-block"><strong>Access allowed</strong><PermissionPicker value={access} onChange={setAccess} /></div>
          <div className="admin-form-actions"><button className="primary-button" disabled={saving || access.length === 0}>{saving ? 'Creating…' : 'Create account'}</button></div>
        </form>
      </section>
      <section className="surface-card admin-card admin-list-card">
        <div className="admin-card-heading"><div><h2>Staff accounts</h2><p>Change an account’s permissions or deactivate it.</p></div></div>
        {users.map((account) => <StaffUserEditor key={account.id} account={account} onNotify={onNotify} onRefresh={onRefresh} />)}
        {users.length === 0 && <div className="table-empty">No staff accounts found.</div>}
      </section>
    </div>
  )
}

function StaffUserEditor({ account, onNotify, onRefresh }: {
  account: SetupUser
  onNotify: (message: string) => void
  onRefresh: () => Promise<void>
}) {
  const [fullName, setFullName] = useState(account.full_name)
  const [password, setPassword] = useState('')
  const [active, setActive] = useState(account.active)
  const [permissions, setPermissions] = useState<AppPermission[]>(account.permissions)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    setFullName(account.full_name)
    setActive(account.active)
    setPermissions(account.permissions)
  }, [account])

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSaving(true)
    try {
      await posApi.updateUser(account.id, { full_name: fullName, password: password || null, active, permissions })
      await onRefresh()
      setPassword('')
      onNotify(`Updated ${account.username}`)
    } catch (error: unknown) {
      onNotify(`Could not update ${account.username}: ${errorMessage(error)}`)
    } finally {
      setSaving(false)
    }
  }

  return <details className="staff-access-row">
    <summary><span><strong>{account.full_name}</strong><small>{account.username} · {account.role}</small></span><span className={`status-pill ${account.active ? 'paid' : 'inactive'}`}><i />{account.active ? 'Active' : 'Disabled'}</span></summary>
    <form className="admin-form" onSubmit={(event) => void save(event)}>
      <div className="admin-form-grid">
        <AdminField label="Full name"><input required maxLength={100} value={fullName} onChange={(event) => setFullName(event.target.value)} /></AdminField>
        <AdminField label="Reset password (optional)"><input type="password" minLength={8} autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} /></AdminField>
      </div>
      <div className="admin-permission-block"><strong>Allowed access</strong><PermissionPicker value={permissions} onChange={setPermissions} /></div>
      <label className="admin-check"><input type="checkbox" checked={active} onChange={(event) => setActive(event.target.checked)} /> Account active</label>
      <div className="admin-form-actions"><button className="primary-button" disabled={saving || permissions.length === 0}>{saving ? 'Saving…' : 'Save access'}</button></div>
    </form>
  </details>
}

function InventoryManagement() {
  const ingredients = [
    { name: 'Alphonso mango', category: 'Fresh produce', qty: '2.4 kg', minimum: '5 kg', status: 'Low stock', value: '₹1,080', emoji: '🥭' },
    { name: 'Chicken breast', category: 'Meat & poultry', qty: '18.5 kg', minimum: '8 kg', status: 'In stock', value: '₹7,400', emoji: '🍗' },
    { name: 'Basmati rice', category: 'Grains & pulses', qty: '32 kg', minimum: '10 kg', status: 'In stock', value: '₹4,160', emoji: '🌾' },
    { name: 'Fresh cream', category: 'Dairy', qty: '0 kg', minimum: '3 kg', status: 'Out of stock', value: '₹0', emoji: '🥛' },
    { name: 'Pistachio', category: 'Nuts & spices', qty: '1.2 kg', minimum: '1 kg', status: 'In stock', value: '₹2,400', emoji: '🥜' },
  ]
  return (
    <>
      <div className="metric-grid compact-metrics"><MetricCard title="Stock value" value="₹2.84L" change="+3.1%" positive icon={PackageCheck} detail="vs. last month" /><MetricCard title="Low stock items" value="04" change="Requires attention" icon={CircleAlert} detail="Restock soon" /><MetricCard title="Out of stock" value="01" change="Menu impacted" icon={ArrowDownRight} detail="Availability" /><MetricCard title="Purchase this month" value="₹86,420" change="12 entries" icon={ReceiptText} detail="July 2025" /></div>
      <section className="surface-card management-table"><div className="management-tools"><div className="search-box history-search"><Search size={16} /><input placeholder="Search ingredients..." /></div><button className="outline-button"><SlidersHorizontal size={15} /> Filters</button><button className="outline-button"><Clock3 size={15} /> Movement history</button></div><div className="table-wrap"><table className="data-table"><thead><tr><th>INGREDIENT</th><th>CATEGORY</th><th>ON HAND</th><th>MIN. LEVEL</th><th>STOCK VALUE</th><th>STATUS</th></tr></thead><tbody>{ingredients.map((item) => <tr key={item.name}><td><div className="menu-item-cell"><span className="ingredient-emoji">{item.emoji}</span><strong>{item.name}</strong></div></td><td>{item.category}</td><td><strong>{item.qty}</strong></td><td>{item.minimum}</td><td><strong>{item.value}</strong></td><td><span className={`status-pill ${item.status === 'In stock' ? 'paid' : item.status === 'Low stock' ? 'warning' : 'inactive'}`}><i />{item.status}</span></td></tr>)}</tbody></table></div></section>
    </>
  )
}

function SettingsManagement({ setup, onNotify, onRefresh }: {
  setup: AdminSetup
  onNotify: (message: string) => void
  onRefresh: () => Promise<void>
}) {
  const [settings, setSettings] = useState<SetupSettings>(setup.settings)
  const [platformText, setPlatformText] = useState(setup.settings.delivery_platforms.join(', '))
  const [hallName, setHallName] = useState('')
  const [hallDescription, setHallDescription] = useState('')
  const [selectedHall, setSelectedHall] = useState<number | null>(setup.halls[0]?.id ?? null)
  const [tableFrom, setTableFrom] = useState('1')
  const [tableTo, setTableTo] = useState('6')
  const [tableSlots, setTableSlots] = useState<TableSlot[]>(['A', 'B', 'C', 'D'])
  const [outletFormOpen, setOutletFormOpen] = useState(false)
  const [hallsOpen, setHallsOpen] = useState(false)
  const [tableRangeError, setTableRangeError] = useState('')
  const [printerName, setPrinterName] = useState('')
  const [printerAddress, setPrinterAddress] = useState('')
  const [printerKind, setPrinterKind] = useState<'windows' | 'network' | 'usb'>('windows')
  const [paperMm, setPaperMm] = useState<58 | 80>(80)
  const [copies, setCopies] = useState(1)
  const [autoPrint, setAutoPrint] = useState(true)
  const [kitchenName, setKitchenName] = useState('')
  const [kitchenPrinterId, setKitchenPrinterId] = useState('')
  const [outletName, setOutletName] = useState('')

  useEffect(() => {
    setSettings(setup.settings)
    setPlatformText(setup.settings.delivery_platforms.join(', '))
    setSelectedHall((current) => setup.halls.some((hall) => hall.id === current) ? current : setup.halls[0]?.id ?? null)
  }, [setup])

  async function savePreferences(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      const saved = await posApi.saveSettings({
        ...settings,
        tax_rate: settings.tax_rate?.trim() || null,
        delivery_platforms: platformText.trim() ? platformText.split(',').map((platform) => platform.trim()) : [],
      })
      setSettings(saved)
      setPlatformText(saved.delivery_platforms.join(', '))
      await onRefresh()
      onNotify('Restaurant billing settings saved')
    } catch (error: unknown) {
      onNotify(`Could not save settings: ${errorMessage(error)}`)
    }
  }

  async function saveHall(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      await posApi.createHall({ name: hallName.trim(), description: hallDescription.trim() })
      await onRefresh()
      setHallName('')
      setHallDescription('')
      onNotify('Hall created')
    } catch (error: unknown) {
      onNotify(`Could not create hall: ${errorMessage(error)}`)
    }
  }

  async function saveTablesRange(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selectedHall) return
    const fromNo = Number(tableFrom)
    const toNo = Number(tableTo)
    if (!Number.isInteger(fromNo) || !Number.isInteger(toNo) || fromNo < 1 || toNo < 1) {
      setTableRangeError('Enter valid positive table numbers.')
      return
    }
    if (fromNo > toNo) {
      setTableRangeError('Descending order is not allowed (e.g. 10 to 1). Enter ascending order like 1 to 6.')
      return
    }
    setTableRangeError('')
    try {
      const result = await posApi.createTablesBulk(selectedHall, {
        from_no: fromNo,
        to_no: toNo,
        slots: tableSlots,
      })
      await onRefresh()
      const skippedText = result.skipped.length ? ` (skipped existing: ${result.skipped.join(', ')})` : ''
      onNotify(`Created ${result.created.length} table${result.created.length === 1 ? '' : 's'}${skippedText}`)
    } catch (error: unknown) {
      const msg = errorMessage(error)
      setTableRangeError(msg)
      onNotify(`Could not create tables: ${msg}`)
    }
  }

  function toggleSetupSlot(slot: TableSlot, checked: boolean) {
    setTableSlots((current) =>
      checked
        ? TABLE_SLOTS.filter((item) => item === slot || current.includes(item))
        : current.filter((item) => item !== slot),
    )
  }

  async function savePrinter(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      await posApi.createPrinter({
        name: printerName.trim(), address: printerAddress.trim(), kind: printerKind,
        paper_mm: paperMm, copies, auto_print: autoPrint,
      })
      await onRefresh()
      setPrinterName('')
      setPrinterAddress('')
      onNotify('Printer saved')
    } catch (error: unknown) {
      onNotify(`Could not save printer: ${errorMessage(error)}`)
    }
  }

  async function saveKitchen(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      await posApi.createKitchen({
        name: kitchenName.trim(),
        printer_id: kitchenPrinterId ? Number(kitchenPrinterId) : null,
      })
      await onRefresh()
      setKitchenName('')
      setKitchenPrinterId('')
      onNotify('Kitchen station created')
    } catch (error: unknown) {
      onNotify(`Could not create kitchen: ${errorMessage(error)}`)
    }
  }

  async function createOutlet(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      await posApi.createOutlet(outletName.trim())
      await onRefresh()
      setOutletName('')
      onNotify('Outlet created with a copy of the current menu and settings')
    } catch (error: unknown) {
      onNotify(`Could not create outlet: ${errorMessage(error)}`)
    }
  }

  return (
    <div className="admin-stack">
      <section className="surface-card admin-card">
        <button
          type="button"
          className="collapsible-section-trigger"
          aria-expanded={outletFormOpen}
          onClick={() => setOutletFormOpen((open) => !open)}
        >
          <span><strong>Create outlet</strong><small>{setup.outlets.length} outlet{setup.outlets.length === 1 ? '' : 's'} configured</small></span>
          <ChevronDown size={18} className={outletFormOpen ? 'rotated' : ''} />
        </button>
        {outletFormOpen && (
          <div className="collapsible-section-body">
            <p className="admin-help">New outlets start with a copy of this outlet’s menu and setup, then operate independently.</p>
            <div className="admin-compact-list">{setup.outlets.map((outlet) => <div key={outlet.id}><strong>{outlet.name}</strong><span>{outlet.id === setup.outlet_id ? 'Selected outlet' : 'Available outlet'}</span></div>)}</div>
            <form className="admin-form admin-form-divider" onSubmit={(event) => void createOutlet(event)}>
              <div className="admin-form-grid">
                <AdminField label="New outlet name"><input required maxLength={100} value={outletName} onChange={(event) => setOutletName(event.target.value)} /></AdminField>
              </div>
              <div className="admin-form-actions"><button className="primary-button" type="submit">Create outlet copy</button></div>
            </form>
          </div>
        )}
      </section>
      <section className="surface-card admin-card">
        <div className="admin-card-heading"><div><h2>Restaurant, tax & receipt</h2><p>Tax settings affect server-side quotes and saved invoices. Font size applies to the browser receipt print view.</p></div></div>
        <form className="admin-form" onSubmit={(event) => void savePreferences(event)}>
          <div className="admin-form-grid">
            <AdminField label="Restaurant name"><input required maxLength={100} value={settings.restaurant_name} onChange={(event) => setSettings({ ...settings, restaurant_name: event.target.value })} /></AdminField>
            <AdminField label="Tax label"><input required maxLength={30} value={settings.tax_label} onChange={(event) => setSettings({ ...settings, tax_label: event.target.value })} /></AdminField>
            <AdminField label="Receipt font size (px)"><input type="number" min="8" max="24" step="1" value={settings.bill_font_size} onChange={(event) => setSettings({ ...settings, bill_font_size: Number(event.target.value) })} /></AdminField>
            <AdminField label="Billing printer · desktop print queue"><select value={settings.billing_printer_id ?? ''} onChange={(event) => setSettings({ ...settings, billing_printer_id: event.target.value ? Number(event.target.value) : null })}><option value="">Not assigned</option>{setup.printers.map((printer) => <option key={printer.id} value={printer.id}>{printer.name}</option>)}</select></AdminField>
            <AdminField label="Delivery platforms · comma separated"><input value={platformText} placeholder="Swiggy, Zomato, Other" onChange={(event) => setPlatformText(event.target.value)} /></AdminField>
          </div>
          <AdminField label="Receipt footer"><textarea rows={2} maxLength={255} value={settings.bill_footer} onChange={(event) => setSettings({ ...settings, bill_footer: event.target.value })} /></AdminField>
          <label className="admin-check"><input type="checkbox" checked={settings.tax_enabled} onChange={(event) => setSettings({ ...settings, tax_enabled: event.target.checked })} /> Enable tax calculations</label>
          <label className="admin-check"><input type="checkbox" checked={settings.global_gst_enabled} onChange={(event) => setSettings({ ...settings, global_gst_enabled: event.target.checked })} /> Apply global GST rates to every item</label>
          {settings.global_gst_enabled && <div className="admin-form-grid">
            <AdminField label="Global CGST (%)"><input type="number" min="0" max="100" step="0.01" value={settings.global_cgst_rate} onChange={(event) => setSettings({ ...settings, global_cgst_rate: event.target.value })} /></AdminField>
            <AdminField label="Global SGST (%)"><input type="number" min="0" max="100" step="0.01" value={settings.global_sgst_rate} onChange={(event) => setSettings({ ...settings, global_sgst_rate: event.target.value })} /></AdminField>
          </div>}
          <label className="admin-check"><input type="checkbox" checked={settings.global_service_enabled} onChange={(event) => setSettings({ ...settings, global_service_enabled: event.target.checked })} /> Use an outlet-wide service charge percentage</label>
          {settings.global_service_enabled && <AdminField label="Global service charge (%)"><input type="number" min="0" max="100" step="0.01" value={settings.global_service_pct} onChange={(event) => setSettings({ ...settings, global_service_pct: event.target.value })} /></AdminField>}
          <div className="admin-form-actions"><button className="primary-button" type="submit">Save billing settings</button></div>
        </form>
        <p className="admin-help">Web receipts use your browser’s print dialog. The selected billing printer is used by the desktop print queue.</p>
      </section>

      <div className="admin-grid">
        <section className="surface-card admin-card">
          <button
            type="button"
            className="collapsible-section-trigger"
            aria-expanded={hallsOpen}
            onClick={() => setHallsOpen((open) => !open)}
          >
            <span><strong>Halls & tables</strong><small>{setup.halls.length} hall{setup.halls.length === 1 ? '' : 's'} configured</small></span>
            <ChevronDown size={18} className={hallsOpen ? 'rotated' : ''} />
          </button>
          {hallsOpen && (
            <div className="collapsible-section-body">
              <p className="admin-help">Add dining rooms and create tables by number range (e.g. 1 to 6, then 9 to 10). Descending order like 10 to 1 is blocked.</p>
              <form className="admin-form" onSubmit={(event) => void saveHall(event)}>
                <div className="admin-form-grid">
                  <AdminField label="New hall name"><input required maxLength={80} value={hallName} onChange={(event) => setHallName(event.target.value)} /></AdminField>
                  <AdminField label="Description"><input maxLength={255} value={hallDescription} onChange={(event) => setHallDescription(event.target.value)} /></AdminField>
                </div>
                <div className="admin-form-actions"><button className="outline-button" type="submit">Create hall</button></div>
              </form>
              <form className="admin-form admin-form-divider" onSubmit={(event) => void saveTablesRange(event)}>
                <div className="admin-form-grid">
                  <AdminField label="Hall"><select required value={selectedHall ?? ''} onChange={(event) => setSelectedHall(Number(event.target.value))}><option value="" disabled>Select hall</option>{setup.halls.map((hall) => <option key={hall.id} value={hall.id}>{hall.name}</option>)}</select></AdminField>
                  <div className="table-range-group">
                    <AdminField label="From table no"><input required type="number" min="1" step="1" value={tableFrom} onChange={(event) => { setTableFrom(event.target.value); setTableRangeError('') }} /></AdminField>
                    <span className="table-range-sep">to</span>
                    <AdminField label="To table no"><input required type="number" min="1" step="1" value={tableTo} onChange={(event) => { setTableTo(event.target.value); setTableRangeError('') }} /></AdminField>
                  </div>
                </div>
                <div className="table-slot-picker">
                  <small>Table seats / solo bill options</small>
                  <div className="table-slot-checks">
                    {TABLE_SLOTS.map((slot) => (
                      <label key={slot} className={`slot-check-pill ${tableSlots.includes(slot) ? 'checked' : ''}`}>
                        <input
                          type="checkbox"
                          checked={tableSlots.includes(slot)}
                          onChange={(event) => toggleSetupSlot(slot, event.target.checked)}
                        />
                        <span>{slot}</span>
                      </label>
                    ))}
                  </div>
                </div>
                {tableRangeError && <div className="day-end-error" role="alert">{tableRangeError}</div>}
                {!tableRangeError && Number(tableFrom) >= 1 && Number(tableTo) >= Number(tableFrom) && (
                  <p className="admin-help">
                    Will create {Number(tableTo) - Number(tableFrom) + 1} table{Number(tableTo) === Number(tableFrom) ? '' : 's'}: {tableFrom} to {tableTo}
                    {tableSlots.length ? ` (${tableSlots.join(', ')})` : ''}
                  </p>
                )}
                <div className="admin-form-actions"><button className="primary-button" type="submit" disabled={!setup.halls.length}>Create tables</button></div>
              </form>
              <div className="admin-compact-list">{setup.halls.map((hall) => <div key={hall.id}><strong>{hall.name}</strong><span>{hall.tables.map((table) => `${table.name}${table.slots?.length ? ` (${table.slots.join('')})` : ''}`).join(', ') || 'No tables yet'}</span></div>)}</div>
            </div>
          )}
        </section>

        <section className="surface-card admin-card">
          <div className="admin-card-heading"><div><h2>Printers & KOT stations</h2><p>KOTs split into new, additional, and cancellation tickets, with item notes routed by kitchen.</p></div></div>
          <form className="admin-form" onSubmit={(event) => void savePrinter(event)}>
            <div className="admin-form-grid">
              <AdminField label="Printer label"><input required maxLength={80} value={printerName} onChange={(event) => setPrinterName(event.target.value)} /></AdminField>
              <AdminField label="Windows printer name / network address"><input required maxLength={200} value={printerAddress} onChange={(event) => setPrinterAddress(event.target.value)} /></AdminField>
              <AdminField label="Connection"><select value={printerKind} onChange={(event) => setPrinterKind(event.target.value as 'windows' | 'network' | 'usb')}><option value="windows">Windows</option><option value="network">Network</option><option value="usb">USB</option></select></AdminField>
              <AdminField label="Paper width"><select value={paperMm} onChange={(event) => setPaperMm(event.target.value === '58' ? 58 : 80)}><option value={58}>58 mm</option><option value={80}>80 mm</option></select></AdminField>
              <AdminField label="Copies"><input type="number" min="1" max="5" value={copies} onChange={(event) => setCopies(Number(event.target.value))} /></AdminField>
            </div>
            <label className="admin-check"><input type="checkbox" checked={autoPrint} onChange={(event) => setAutoPrint(event.target.checked)} /> Automatically print routed KOTs</label>
            <div className="admin-form-actions"><button className="outline-button" type="submit">Add printer</button></div>
          </form>
          <form className="admin-form admin-form-divider" onSubmit={(event) => void saveKitchen(event)}>
            <div className="admin-form-grid">
              <AdminField label="Kitchen / production station"><input required maxLength={80} value={kitchenName} onChange={(event) => setKitchenName(event.target.value)} /></AdminField>
              <AdminField label="KOT printer"><select value={kitchenPrinterId} onChange={(event) => setKitchenPrinterId(event.target.value)}><option value="">No printer assigned</option>{setup.printers.map((printer) => <option key={printer.id} value={printer.id}>{printer.name}</option>)}</select></AdminField>
            </div>
            <div className="admin-form-actions"><button className="primary-button" type="submit">Add kitchen station</button></div>
          </form>
          <div className="admin-compact-list">{setup.kitchens.map((kitchen) => <KitchenRoutingEditor key={kitchen.id} kitchen={kitchen} printers={setup.printers} onNotify={onNotify} onRefresh={onRefresh} />)}</div>
        </section>
      </div>
    </div>
  )
}

function KitchenRoutingEditor({ kitchen, printers, onNotify, onRefresh }: {
  kitchen: SetupKitchen
  printers: SetupPrinter[]
  onNotify: (message: string) => void
  onRefresh: () => Promise<void>
}) {
  const [name, setName] = useState(kitchen.name)
  const [printerId, setPrinterId] = useState(kitchen.printer_id ? String(kitchen.printer_id) : '')

  useEffect(() => {
    setName(kitchen.name)
    setPrinterId(kitchen.printer_id ? String(kitchen.printer_id) : '')
  }, [kitchen])

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    try {
      await posApi.updateKitchen(kitchen.id, { name: name.trim(), printer_id: printerId ? Number(printerId) : null })
      await onRefresh()
      onNotify(`Updated ${name}`)
    } catch (error: unknown) {
      onNotify(`Could not update kitchen: ${errorMessage(error)}`)
    }
  }

  return <form className="admin-kitchen-row" onSubmit={(event) => void save(event)}>
    <AdminField label="Kitchen / station"><input required maxLength={80} value={name} onChange={(event) => setName(event.target.value)} /></AdminField>
    <AdminField label="KOT printer"><select value={printerId} onChange={(event) => setPrinterId(event.target.value)}><option value="">KDS only</option>{printers.map((printer) => <option key={printer.id} value={printer.id}>{printer.name}</option>)}</select></AdminField>
    <button className="outline-button admin-edit-button" type="submit">Save route</button>
  </form>
}

function GenericManagement({ page }: { page: Page }) {
  const isCustomers = page === 'Customers'
  const isStaff = page === 'Staff'
  const isReports = page === 'Reports'
  const cards = isCustomers
    ? [['Total guests', '1,284'], ['Returning guests', '68%'], ['Loyalty points issued', '12,480'], ['Avg. visits / month', '2.6']]
    : isStaff
      ? [['Active team members', '18'], ['On shift now', '07'], ['Hours this week', '248 hrs'], ['Open shifts', '02']]
      : isReports
        ? [['Gross sales', '₹48,290'], ['Net sales', '₹45,860'], ['GST collected', '₹2,430'], ['Bills generated', '126']]
        : [['Operating expenses', '₹12,840'], ['Pending approvals', '03'], ['This month', '₹1.42L'], ['Expense ratio', '28.4%']]
  return (
    <>
      <div className="metric-grid compact-metrics">{cards.map(([label, value], index) => <MetricCard key={label} title={label} value={value} change={index === 0 ? '+8.4%' : index === 1 ? 'This month' : 'Today'} positive={index === 0} icon={[UsersRound, BarChart3, Banknote, ReceiptText][index]} detail={index === 0 ? 'vs. last period' : 'Updated just now'} />)}</div>
      <section className="surface-card report-preview"><div className="card-heading"><div><h2>{isCustomers ? 'Guest activity' : isStaff ? 'Team overview' : isReports ? 'Sales performance' : 'Recent expenses'}</h2><p>{isCustomers ? 'Your guests are at the heart of every service.' : isStaff ? 'A quick view of your restaurant team.' : isReports ? 'Your daily revenue at a glance.' : 'Keep track of your operating costs.'}</p></div><button className="outline-button">This week <ChevronDown size={14} /></button></div><div className="report-empty"><span className="report-empty-icon">{isCustomers ? '👋' : isStaff ? '👥' : isReports ? '📊' : '🧾'}</span><strong>Your {page.toLowerCase()} workspace is ready</strong><span>Connect this view to your restaurant data to see live information.</span></div></section>
    </>
  )
}

function LoginScreen({ error, loading, onSubmit }: {
  error: string
  loading: boolean
  onSubmit: (username: string, password: string) => Promise<void>
}) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  return (
    <main className="login-screen">
      <form className="login-card" onSubmit={(event) => {
        event.preventDefault()
        void onSubmit(username.trim(), password)
      }}>
        <div className="brand-mark login-mark"><UtensilsCrossed size={21} /></div>
        <div className="eyebrow">SQL SERVER · RESTAURANT POS</div>
        <h1>Sign in to billing</h1>
        <p>Sign in with your restaurant account. Your access is limited to the permissions assigned by your administrator.</p>
        <label htmlFor="login-username">Username</label>
        <input id="login-username" autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} required />
        <label htmlFor="login-password">Password</label>
        <input id="login-password" type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required />
        {error && <div className="login-error" role="alert">{error}</div>}
        <button className="primary-button login-submit" type="submit" disabled={loading}>
          {loading ? 'Connecting…' : 'Sign in'}
        </button>
      </form>
    </main>
  )
}

function ReceiptModal({ invoice, onClose }: { invoice: CreatedInvoice; onClose: () => void }) {
  const totals = invoice.totals
  return (
    <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <section className="payment-modal receipt-modal" style={{ fontSize: `${invoice.receipt.font_size}px` }} role="dialog" aria-modal="true" aria-labelledby="receipt-title">
        <div className="modal-top">
          <span className="payment-symbol"><ReceiptText size={20} /></span>
          <button className="icon-button" onClick={onClose} aria-label="Close receipt"><X size={19} /></button>
        </div>
        <div className="modal-title receipt-title">
          <strong className="receipt-restaurant-name">{invoice.receipt.restaurant_name}</strong>
          <div className="eyebrow">PAID INVOICE · {invoice.order_no}</div>
          <h2 id="receipt-title">{invoice.invoice_no}</h2>
          <p>{new Date(invoice.created_at).toLocaleString('en-IN')}</p>
        </div>
        <div className="receipt-items">
          {invoice.items.map((item, index) => (
            <div className="receipt-item" key={`${item.name}-${index}`}>
              <span>{item.name}{item.note && <small>{item.note}</small>}<small>{item.quantity} × {rupees(Number(item.unit_price))}</small></span>
              <strong>{rupees(Number(item.unit_price) * item.quantity)}</strong>
            </div>
          ))}
        </div>
        <div className="checkout-breakdown receipt-breakdown">
          <div><span>Subtotal</span><strong>{rupees(Number(totals.subtotal))}</strong></div>
          {Number(totals.cgst) > 0 && <div><span>{totals.tax_label} · CGST</span><strong>{rupees(Number(totals.cgst))}</strong></div>}
          {Number(totals.sgst) > 0 && <div><span>{totals.tax_label} · SGST</span><strong>{rupees(Number(totals.sgst))}</strong></div>}
          {Number(totals.igst) > 0 && <div><span>IGST</span><strong>{rupees(Number(totals.igst))}</strong></div>}
          {Number(totals.service_charge) > 0 && <div><span>Service charge</span><strong>{rupees(Number(totals.service_charge))}</strong></div>}
          {Number(totals.container_charge) > 0 && <div><span>Container charge</span><strong>{rupees(Number(totals.container_charge))}</strong></div>}
          {Number(totals.round_off) !== 0 && <div><span>Round off</span><strong>{rupees(Number(totals.round_off))}</strong></div>}
          <div className="receipt-total"><span>Total paid · {invoice.payment_method.toUpperCase()}</span><strong>{rupees(Number(totals.total))}</strong></div>
          {invoice.payment_method === 'cash' && Number(invoice.change) > 0 && (
            <div className="change-row"><span>Change returned</span><strong>{rupees(Number(invoice.change))}</strong></div>
          )}
        </div>
        {invoice.receipt.footer && <p className="receipt-footer">{invoice.receipt.footer}</p>}
        <div className="receipt-actions">
          <button className="outline-button" onClick={() => window.print()}><Printer size={15} /> Print receipt</button>
          <button className="primary-button" onClick={onClose}>New bill</button>
        </div>
      </section>
    </div>
  )
}

function PaymentModal({ amountReceived, method, subtotal, quote, total, onAmount, onClose, onConfirm, onMethod, submitting }: {
  amountReceived: string
  method: PaymentMethod
  subtotal: number
  quote: BillQuote
  total: number
  onAmount: (value: string) => void
  onClose: () => void
  onConfirm: () => void
  onMethod: (method: PaymentMethod) => void
  submitting: boolean
}) {
  const methods: { name: PaymentMethod; icon: LucideIcon; helper: string }[] = [
    { name: 'Cash', icon: Banknote, helper: 'Notes & coins' },
    { name: 'UPI', icon: Smartphone, helper: 'QR or UPI ID' },
    { name: 'Card', icon: CreditCard, helper: 'Credit or debit' },
  ]
  const received = Number(amountReceived || 0)
  const change = Math.max(0, received - total)
  const quickAmounts = [...new Set([500, 1000, Math.ceil(total / 100) * 100])]
  return (
    <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <section className="payment-modal" role="dialog" aria-modal="true" aria-labelledby="payment-title">
        <div className="modal-top"><span className="payment-symbol"><CreditCard size={20} /></span><button className="icon-button" onClick={onClose} aria-label="Close payment" disabled={submitting}><X size={19} /></button></div>
        <div className="modal-title"><div className="eyebrow">NEW BILL · {new Date().toLocaleDateString('en-IN', { day: '2-digit', month: 'short' }).toUpperCase()}</div><h2 id="payment-title">Complete payment</h2><p>Choose how your guest would like to pay.</p></div>
        <div className="checkout-total"><span>Total payable</span><strong>{rupees(total)}</strong><small>Tax calculated from the saved menu settings</small></div>
        <div className="payment-method-grid">{methods.map(({ name, icon: Icon, helper }) => <button key={name} className={`payment-method ${method === name ? 'active' : ''}`} onClick={() => onMethod(name)}><Icon size={19} /><strong>{name}</strong><small>{helper}</small>{method === name && <span className="method-check"><Check size={12} /></span>}</button>)}</div>
        <label className="amount-label" htmlFor="amount-received">Amount received <span>{method === 'Cash' ? 'Enter cash received' : 'Full amount'}</span></label>
        <div className="amount-input-wrap"><span>₹</span><input id="amount-received" type="number" min="0" step="0.01" inputMode="decimal" value={amountReceived} onChange={(event) => onAmount(event.target.value)} /></div>
        {method === 'Cash' && <div className="cash-quick-amounts">{quickAmounts.map((value) => <button key={value} onClick={() => onAmount(String(value))}>{value === Math.ceil(total / 100) * 100 ? 'Exact + change' : rupees(value)}</button>)}</div>}
        <div className="checkout-breakdown">
          <div><span>Subtotal</span><strong>{rupees(subtotal)}</strong></div>
          {Number(quote.cgst) > 0 && <div><span>{quote.tax_label} · CGST</span><strong>{rupees(Number(quote.cgst))}</strong></div>}
          {Number(quote.sgst) > 0 && <div><span>{quote.tax_label} · SGST</span><strong>{rupees(Number(quote.sgst))}</strong></div>}
          {Number(quote.igst) > 0 && <div><span>IGST</span><strong>{rupees(Number(quote.igst))}</strong></div>}
          {Number(quote.service_charge) > 0 && <div><span>Service charge</span><strong>{rupees(Number(quote.service_charge))}</strong></div>}
          {Number(quote.container_charge) > 0 && <div><span>Container charge</span><strong>{rupees(Number(quote.container_charge))}</strong></div>}
          {Number(quote.round_off) !== 0 && <div><span>Round off</span><strong>{rupees(Number(quote.round_off))}</strong></div>}
          {method === 'Cash' && change > 0 && <div className="change-row"><span>Change due</span><strong>{rupees(change)}</strong></div>}
        </div>
        <button className="confirm-payment" onClick={onConfirm} disabled={submitting || !Number.isFinite(received) || received < total}><span><CircleCheck size={17} /> {submitting ? 'Saving invoice…' : 'Confirm payment'}</span><strong>{rupees(total)} <ArrowRight size={16} /></strong></button>
        <div className="payment-security"><CircleCheck size={13} /> Invoice and payment are saved in SQL Server</div>
      </section>
    </div>
  )
}

export default App
