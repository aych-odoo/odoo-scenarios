# Runs inside `odoo-bin shell` (the `env` variable is available). The runner commits at the end.
env['res.partner'].create({'name': 'Gemini Furniture', 'is_company': True, 'email': 'contact@gemini.example.com'})
env['product.product'].create({'name': 'Office Chair', 'list_price': 120.0, 'sale_ok': True})
env['res.users'].create({
    'name': 'Sara Lopez',
    'login': 'sara',
    'password': 'sara',
    'group_ids': [(6, 0, [env.ref('sales_team.group_sale_salesman').id])],
})
