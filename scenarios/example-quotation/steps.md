# Create and confirm a quotation

**Mode:** demo · **Modules:** Sales (`sale_management`)

## Users
| login | role |
|---|---|
| admin | Administrator (only used off camera) |
| sara | Salesperson (Sales: User - Own Documents) |

## Seeded data
- Customer **Gemini Furniture**
- Product **Office Chair**, sold at 120.00
- User **Sara** (salesperson)

## Steps
1. `[background]` Create the customer, the product and Sara's user.
2. `[on camera]` Intro caption: Sara needs to quote 5 office chairs for Gemini Furniture.
3. `[on camera]` Sara logs in with her own account.
4. `[on camera]` Sara opens the **Sales** app from the home screen.
5. `[on camera]` She clicks **New** to start a quotation.
6. `[on camera]` She types "Gemini" in **Customer** and picks **Gemini Furniture** from the dropdown.
7. `[on camera]` On the **Order Lines** tab she clicks **Add Line**, types "Office Chair" in the **Description** cell and picks it from the dropdown.
8. `[on camera]` She sets the **Quantity** to 5.
9. `[on camera]` She clicks **Confirm**. The status bar moves from *Quotation* to *Sales Order*.

## Assumptions
- No email is sent (the "Send by Email" step is skipped, so no mail server is needed).

## Found while checking the flow
- There is no "Product" column on a new order line. The product is picked by typing in the **Description** cell.
- The empty line gives no hint that a product is expected there.

## Expected result
A confirmed sales order for 5 × Office Chair for Gemini Furniture, owned by Sara.
