-- Seed initial demo household and synthetic categories
INSERT INTO public.households (id, name, status, default_currency)
VALUES (
    'a0000000-0000-0000-0000-000000000001',
    'Hogar Familia Demo',
    'active',
    'COP'
)
ON CONFLICT (id) DO NOTHING;
