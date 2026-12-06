"""Datos comunes a todas las plantillas."""


def rol(request):
    """Perfil del usuario (rol productor o agrónomo) para el menú y los textos de la plantilla base."""
    if not request.user.is_authenticated:
        return {}
    from .acceso import perfil
    return {"perfil_usuario": perfil(request.user)}
