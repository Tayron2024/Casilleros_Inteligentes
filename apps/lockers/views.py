"""Vistas HTML de casilleros: sala del usuario y panel de administración."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render


@login_required
def sala(request):
    """Sala personal: reserva, sincronización y control del casillero."""
    return render(request, 'accounts/sala.html')


@login_required
def gestion(request):
    """Panel de administración, reservado al personal."""
    if not request.user.is_staff:
        return redirect('sala')
    return render(request, 'accounts/gestion.html')
