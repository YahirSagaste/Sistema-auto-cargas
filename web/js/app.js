function navegarA(modulo) {
    const pages = {
        cargasAutomaticas: 'pageCargasAutomaticas',
        cargasBitacora: 'pageCargasBitacora'
    };
    const navButtons = {
        cargasAutomaticas: 'navCargasAutomaticas',
        cargasBitacora: 'navCargasBitacora'
    };
    if (!pages[modulo]) return;

    document.querySelectorAll('.page').forEach(page => page.classList.remove('active'));
    document.querySelectorAll('.nav-btn').forEach(button => button.classList.remove('active'));
    document.getElementById(pages[modulo]).classList.add('active');
    document.getElementById(navButtons[modulo]).classList.add('active');
}
