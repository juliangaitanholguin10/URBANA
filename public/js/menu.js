// Menú móvil y lista de colecciones. Sin JavaScript, los enlaces del pie llevan a lo mismo.
const menu = document.querySelector('#menu');
document.querySelector('[data-abrir-menu]').addEventListener('click', () => menu.showModal());
document.querySelector('[data-cerrar-menu]').addEventListener('click', () => menu.close());
// Al pasar a escritorio el menú móvil ya no tiene botón que lo controle.
matchMedia('(min-width: 860px)').addEventListener('change', event => { if (event.matches) menu.close(); });

const group = document.querySelector('.desplegable');
if (group) {
  document.addEventListener('click', event => { if (!group.contains(event.target)) group.open = false; });
  group.addEventListener('focusout', event => { if (event.relatedTarget && !group.contains(event.relatedTarget)) group.open = false; });
  group.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    group.open = false;
    group.querySelector('summary').focus();
  });
}
