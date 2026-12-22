$(document).ready(function (e) {
    // Tapping the button opens or closes the menu, and tapping anywhere else closes it
    $(document).on('click', function(e) {
        let button = $('#header-dropdown-button');
        let open = $(e.target).closest(button).length > 0 && !$('.header-dropdown-content').hasClass('show');
        $('.header-dropdown-content').toggleClass('show', open);
        button.attr('aria-expanded', open);
    });
    $('#header-checkout-image').css({"width": $('#header-checkout-image').height()});
});
$(window).resize(function () {
    $('#header-checkout-image').css({"width": $('#header-checkout-image').height()});
})