async function api(url, options={}) {
  const response=await fetch(url,options);
  let data={}; try{data=await response.json()}catch(_){}
  if(!response.ok){
    const error=new Error(data.detail||"Request failed");
    error.status=response.status;
    throw error;
  }
  return data;
}
function money(value){return "Rs. "+Number(value).toLocaleString("en-IN",{maximumFractionDigits:2,minimumFractionDigits:2})}
function productFormData(form){
  const data=new FormData(form);
  if(data.get("discount_price")==="")data.delete("discount_price");
  ["thumbnail"].forEach(name=>{
    const file=data.get(name);
    if(file&&typeof file!=="string"&&!file.name)data.delete(name);
  });
  return data;
}
function openRazorpay(result,button){
  const message=document.getElementById("checkout-message")||document.getElementById("order-retry-message");
  const showMessage=text=>{if(message)message.textContent=text};
  const enableButton=()=>{if(button)button.disabled=false};
  const setRetryLabel=()=>{if(button)button.textContent="Retry Payment"};
  if(!window.Razorpay){showMessage("Razorpay checkout library could not be loaded.");enableButton();return}
  let eventSettled=false;
  const recordEvent=async event=>{
    try{
      await api(`/api/payments/${result.order_id}/event`,{
        method:"POST",
        headers:{"Content-Type":"application/x-www-form-urlencoded"},
        body:`event=${event}`,
      });
    }catch(error){showMessage(error.message)}
    failedOrderId=result.order_id;
    enableButton();
    setRetryLabel();
  };
  const options={
    key:result.payment.key_id,
    amount:Math.round(result.payment.amount*100),
    currency:result.payment.currency,
    name:"TechVolt",
    description:result.order_number,
    order_id:result.payment.gateway_order_id,
    handler:async function(response){
      try{
        await api(`/api/payments/${result.order_id}/verify`,{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body:new URLSearchParams({
          razorpay_order_id:response.razorpay_order_id,
          razorpay_payment_id:response.razorpay_payment_id,
          razorpay_signature:response.razorpay_signature
        })});
        eventSettled=true;
        window.location.href=`/confirmation/${result.order_number}`;
      }catch(error){showMessage(error.message);enableButton();setRetryLabel()}
    },
    modal:{ondismiss:function(){if(!eventSettled){showMessage("Payment cancelled. You can retry this order.");recordEvent("cancelled")}}}
  };
  const checkout=new window.Razorpay(options);
  checkout.on("payment.failed",function(){eventSettled=true;showMessage("Payment failed. You can retry this order.");recordEvent("failed")});
  checkout.open();
}
function toggleMenu(){document.getElementById("main-navigation").classList.toggle("open")}
let failedOrderId=null;
function isStorePreview(){return document.body.dataset.storePreview==="true"}
async function continueToLogin(action){
  if(action){
    await api("/api/auth/pending-action",{
      method:"POST",
      headers:{"Content-Type":"application/x-www-form-urlencoded"},
      body:`action=${encodeURIComponent(action.type)}&product_id=${action.productId}`,
    });
  }
  window.location.href="/login";
}
async function addCourseToCart(productId){
  if(isStorePreview())return;
  try{
    await api("/api/cart/add",{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body:`product_id=${productId}&quantity=1`});
    window.location.href="/cart";
  }catch(error){
    if(error.message==="Login required"){
      try{await continueToLogin({type:"cart",productId})}
      catch(pendingError){alert(pendingError.message)}
    }else alert(error.message);
  }
}
function buyCourse(productId){if(!isStorePreview())window.location.href="/buy/"+productId}
async function loadCart(){
  const container=document.getElementById("cart-items");if(!container)return;
  try{
    const cart=await api("/api/cart");
    if(!cart.items.length){container.innerHTML='<div class="empty-state"><h2>Your cart is empty</h2><a class="button primary" href="/products">Explore Products</a></div>';document.getElementById("checkout-link").style.pointerEvents="none";document.getElementById("checkout-link").style.opacity=".5"}
    else container.innerHTML=cart.items.map(item=>`<article class="cart-item"><img src="${item.image_url}" alt="${item.name}"><div><strong>${item.name}</strong><p>${money(item.price)}</p></div><div class="cart-item-controls">${item.product_type==="physical"?`<input type="number" min="1" max="${item.stock}" value="${item.quantity}" onchange="updateCartQuantity(${item.product_id},this.value)">`:"<span>Quantity 1</span>"}<button class="button secondary small" onclick="removeCartItem(${item.product_id})">Remove</button></div></article>`).join("");
    document.getElementById("cart-item-count").textContent=cart.item_count||0;
    document.getElementById("cart-subtotal").textContent=money(cart.subtotal);
    document.getElementById("cart-total").textContent=money(cart.total);
  }catch(error){
    if(error.message==="Login required"){window.location.href="/login"}else container.innerHTML=`<div class="empty-state">${error.message}</div>`;
  }
}
async function updateCartQuantity(productId,quantity){try{await api("/api/cart/update",{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body:`product_id=${productId}&quantity=${quantity}`});loadCart()}catch(error){alert(error.message)}}
async function removeCartItem(productId){try{await api("/api/cart/remove",{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body:`product_id=${productId}`});loadCart()}catch(error){alert(error.message)}}
async function retryPayment(paymentMethod){
  if(!failedOrderId)return;
  try{
    const result=await api(`/api/payments/${failedOrderId}/retry`,{
      method:"POST",
      headers:{"Content-Type":"application/x-www-form-urlencoded"},
      body:`payment_method=${encodeURIComponent(paymentMethod)}`,
    });
    if(result.payment_mode==="razorpay")openRazorpay(result,document.getElementById("place-order-button"));
  }catch(error){document.getElementById("checkout-message").textContent=error.message}
}
async function retryExistingPayment(orderId,paymentMethod){
  const message=document.getElementById("order-retry-message");
  try{
    const result=await api(`/api/payments/${orderId}/retry`,{
      method:"POST",
      headers:{"Content-Type":"application/x-www-form-urlencoded"},
      body:`payment_method=${encodeURIComponent(paymentMethod)}`,
    });
    if(result.payment_mode==="razorpay"){openRazorpay(result,null);return}
  }catch(error){if(message)message.textContent=error.message}
}
async function loadCheckout(){
  const container=document.getElementById("checkout-items");if(!container)return;
  try{const cart=await api("/api/cart?checkout=true");container.innerHTML=cart.items.map(item=>`<div class="checkout-summary-item"><span>${item.name} x ${item.quantity}</span><strong>${money(item.line_total)}</strong></div>`).join("");document.getElementById("checkout-total").textContent=money(cart.total)}catch(error){document.getElementById("checkout-message").textContent=error.message}
}
document.addEventListener("DOMContentLoaded",()=>{
  loadCart();loadCheckout();
  let selectedAuthTab="login";
  const setAuthPanel=panel=>{
    if(panel==="signup")selectedAuthTab="signup";
    else if(panel!=="otp-verify")selectedAuthTab="login";
    document.querySelectorAll("[data-auth-panel]").forEach(form=>{
      form.hidden=form.dataset.authPanel!==panel;
    });
    document.querySelectorAll("[data-auth-tab]").forEach(tab=>{
      const active=tab.dataset.authTab===selectedAuthTab;
      tab.classList.toggle("active",active);
      tab.setAttribute("aria-selected",active?"true":"false");
    });
    const message=document.getElementById("auth-message");
    if(message)message.textContent="";
  };
  let otpPurpose="signup";
  let otpRequestPending=false;
  let resendTimer=null;
  const updateCooldown=(button,seconds)=>{
    if(!button)return;
    if(resendTimer)clearInterval(resendTimer);
    let remaining=Math.max(0,Number(seconds)||0);
    button.disabled=remaining>0;
    button.textContent=remaining>0?`Resend in ${remaining}s`:"Resend code";
    if(remaining>0)resendTimer=setInterval(()=>{
      remaining-=1;
      button.disabled=remaining>0;
      button.textContent=remaining>0?`Resend in ${remaining}s`:"Resend code";
      if(remaining<=0){clearInterval(resendTimer);resendTimer=null}
    },1000);
  };
  const showAuthMessage=text=>{
    const message=document.getElementById("auth-message");
    if(message)message.textContent=text;
  };
  const openOtpStep=(email,purpose,result)=>{
    otpPurpose=purpose;
    selectedAuthTab=purpose==="signup"?"signup":"login";
    document.getElementById("otp-verify-heading").textContent=
      purpose==="signup"?"Verify Signup Email":"Login with Email OTP";
    document.getElementById("otp-verify-instruction").firstChild.textContent=
      purpose==="signup"
        ?"Enter the 6-digit code sent to "
        :"Enter the login code sent to ";
    document.getElementById("otp-email").value=email;
    document.getElementById("otp-email-label").textContent=email;
    document.getElementById("otp-code").value="";
    setAuthPanel("otp-verify");
    showAuthMessage(result.development_otp
      ?`Development OTP: ${result.development_otp}`
      :"Enter the verification code sent to your email.");
    updateCooldown(document.getElementById("otp-resend-button"),30);
  };
  const requestEmailOtp=async(email,purpose)=>{
    if(otpRequestPending)return;
    otpRequestPending=true;
    try{
      const result=await api("/api/auth/request-otp",{
        method:"POST",
        headers:{"Content-Type":"application/x-www-form-urlencoded"},
        body:`email=${encodeURIComponent(email)}`,
      });
      openOtpStep(email,purpose,result);
    }finally{
      otpRequestPending=false;
    }
  };
  const showOtpCooldown=(error,email,purpose)=>{
    if(error.status!==429)return false;
    const wait=Number((error.message.match(/wait\s+(\d+)/i)||[])[1])||30;
    openOtpStep(email,purpose,{});
    updateCooldown(document.getElementById("otp-resend-button"),wait);
    showAuthMessage(
      `A recent OTP request is still cooling down. Enter its code if received, or wait ${wait} seconds before requesting another.`
    );
    return true;
  };
  document.querySelectorAll("[data-auth-tab]").forEach(tab=>{
    tab.addEventListener("click",()=>setAuthPanel(tab.dataset.authTab));
  });
  document.querySelectorAll("[data-auth-back]").forEach(button=>{
    button.addEventListener("click",()=>setAuthPanel(button.dataset.authBack));
  });
  const forgotLink=document.getElementById("forgot-password-link");
  if(forgotLink)forgotLink.addEventListener("click",()=>setAuthPanel("forgot"));
  const otpLoginLink=document.getElementById("otp-login-link");
  if(otpLoginLink)otpLoginLink.addEventListener("click",()=>setAuthPanel("otp-login"));

  const passwordLogin=document.getElementById("password-login-form");
  if(passwordLogin)passwordLogin.addEventListener("submit",async event=>{
    event.preventDefault();
    try{
      const result=await api("/api/auth/password-login",{method:"POST",body:new FormData(passwordLogin)});
      window.location.href=result.redirect||"/account";
    }catch(error){showAuthMessage(error.message)}
  });
  const signup=document.getElementById("signup-form");
  if(signup)signup.addEventListener("submit",async event=>{
    event.preventDefault();
    if(signup.dataset.submitting==="true")return;
    signup.dataset.submitting="true";
    const form=new FormData(signup);
    const submitButton=signup.querySelector('button[type="submit"]');
    if(submitButton)submitButton.disabled=true;
    try{
      const result=await api("/api/auth/signup",{method:"POST",body:form});
      try{
        await requestEmailOtp(result.email,"signup");
      }catch(error){
        if(showOtpCooldown(error,result.email,"signup"))return;
        throw error;
      }
    }catch(error){showAuthMessage(error.message)}
    finally{
      delete signup.dataset.submitting;
      if(submitButton)submitButton.disabled=false;
    }
  });
  const otpLogin=document.getElementById("otp-login-form");
  if(otpLogin)otpLogin.addEventListener("submit",async event=>{
    event.preventDefault();
    const email=String(new FormData(otpLogin).get("email")||"");
    try{
      await requestEmailOtp(email,"login");
    }catch(error){
      if(!showOtpCooldown(error,email,"login"))showAuthMessage(error.message);
    }
  });
  const otpVerify=document.getElementById("otp-verify-form");
  if(otpVerify)otpVerify.addEventListener("submit",async event=>{
    event.preventDefault();
    try{
      const result=await api("/api/auth/verify-otp",{
        method:"POST",
        headers:{"Content-Type":"application/x-www-form-urlencoded"},
        body:new URLSearchParams({
          email:document.getElementById("otp-email").value,
          otp:document.getElementById("otp-code").value,
        }),
      });
      window.location.href=result.redirect||"/account";
    }catch(error){showAuthMessage(error.message)}
  });
  const resendOtp=document.getElementById("otp-resend-button");
  if(resendOtp)resendOtp.addEventListener("click",async()=>{
    try{
      await requestEmailOtp(document.getElementById("otp-email").value,otpPurpose);
    }catch(error){
      const wait=Number((error.message.match(/wait\s+(\d+)/i)||[])[1])||30;
      updateCooldown(resendOtp,wait);
      showAuthMessage(error.message);
    }
  });
  const forgotRequest=document.getElementById("forgot-request-form");
  if(forgotRequest)forgotRequest.addEventListener("submit",async event=>{
    event.preventDefault();
    try{
      const form=new FormData(forgotRequest);
      const result=await api("/api/auth/forgot-password",{method:"POST",body:form});
      const reset=document.getElementById("forgot-reset-form");
      reset.elements.email.value=form.get("email");
      setAuthPanel("forgot-reset");
      showAuthMessage(result.development_otp
        ?`Development reset OTP: ${result.development_otp}`
        :"If the account is eligible, a reset code has been sent.");
      updateCooldown(document.getElementById("forgot-resend-button"),30);
    }catch(error){showAuthMessage(error.message)}
  });
  const forgotReset=document.getElementById("forgot-reset-form");
  if(forgotReset)forgotReset.addEventListener("submit",async event=>{
    event.preventDefault();
    try{
      await api("/api/auth/reset-password",{method:"POST",body:new FormData(forgotReset)});
      forgotReset.reset();
      setAuthPanel("login");
      showAuthMessage("Password updated. You can now login.");
    }catch(error){showAuthMessage(error.message)}
  });
  const resendForgot=document.getElementById("forgot-resend-button");
  if(resendForgot)resendForgot.addEventListener("click",async()=>{
    const form=document.getElementById("forgot-reset-form");
    try{
      const result=await api("/api/auth/forgot-password",{
        method:"POST",
        headers:{"Content-Type":"application/x-www-form-urlencoded"},
        body:`email=${encodeURIComponent(form.elements.email.value)}`,
      });
      showAuthMessage(result.development_otp
        ?`Development reset OTP: ${result.development_otp}`
        :"If the account is eligible, a reset code has been sent.");
      updateCooldown(resendForgot,30);
    }catch(error){
      const wait=Number((error.message.match(/wait\s+(\d+)/i)||[])[1])||30;
      updateCooldown(resendForgot,wait);
      showAuthMessage(error.message);
    }
  });
  const checkout=document.getElementById("checkout-form");
  if(checkout)checkout.addEventListener("submit",async event=>{
    event.preventDefault();const button=document.getElementById("place-order-button");button.disabled=true;button.textContent="Processing...";
    try{
      const form=new FormData(checkout);
      const selectedMethod=form.get("payment_method");
      if(failedOrderId){
        await retryPayment(selectedMethod);
        return;
      }
      const result=await api("/api/checkout",{method:"POST",body:form});
      if(result.payment_mode==="razorpay"){
        openRazorpay(result,button);return;
      }
    }catch(error){document.getElementById("checkout-message").textContent=error.message;button.disabled=false;button.textContent=failedOrderId?"Retry Payment":"Pay with Razorpay Test"}
  });
  document.querySelectorAll('input[name="payment_method"]').forEach(radio=>{
    radio.addEventListener("change",()=>{
      const button=document.getElementById("place-order-button");
      if(button)button.textContent="Continue to Razorpay Test Checkout";
    });
  });
  const tracking=document.getElementById("tracking-form");
  if(tracking)tracking.addEventListener("submit",event=>{event.preventDefault();const reference=document.getElementById("tracking-reference").value.trim();if(reference)window.location.href=`/tracking/${encodeURIComponent(reference)}`});
  const search=document.getElementById("admin-order-search");const filter=document.getElementById("admin-status-filter");
  async function loadAdminOrders(){const s=search?search.value:"";const f=filter?filter.value:"";try{const rows=await api(`/api/admin/orders?search=${encodeURIComponent(s)}&status_filter=${encodeURIComponent(f)}`);const body=document.getElementById("admin-order-body");if(body)body.innerHTML=rows.map(o=>`<tr><td><strong>${o.order_number}</strong></td><td>${o.customer}</td><td>Rs. ${o.total}</td><td><span class="badge">${o.payment_status}</span></td><td><span class="badge">${o.status}</span></td><td><a class="button secondary small" href="/admin/orders/${o.id}">View</a></td></tr>`).join("")||'<tr><td colspan="6" class="empty-state">No orders found.</td></tr>'}catch(error){console.error(error)}}
  if(search){search.addEventListener("input",loadAdminOrders)}if(filter){filter.addEventListener("change",loadAdminOrders)}
  const courseForm=document.getElementById("course-create-form");
  if(courseForm)courseForm.addEventListener("submit",async event=>{event.preventDefault();try{const form=productFormData(courseForm);await api("/api/admin/courses",{method:"POST",body:form});document.getElementById("course-create-message").textContent="Course or product created";setTimeout(()=>location.reload(),700)}catch(error){document.getElementById("course-create-message").textContent=error.message}});
  document.querySelectorAll('input[type="file"][name="thumbnail"]').forEach(input=>{
    input.addEventListener("change",()=>{
      const preview=input.parentElement.querySelector(".image-preview");
      const file=input.files&&input.files[0];
      if(!preview||!file)return;
      if(preview.dataset.previewUrl)URL.revokeObjectURL(preview.dataset.previewUrl);
      preview.dataset.previewUrl=URL.createObjectURL(file);
      preview.src=preview.dataset.previewUrl;
    });
  });
  document.querySelectorAll(".course-edit-form").forEach(form=>{
    form.addEventListener("submit",async event=>{
      event.preventDefault();
      const productId=form.dataset.productId;
      try{await api(`/api/admin/courses/${productId}/update`,{method:"POST",body:productFormData(form)});location.reload()}catch(error){alert(error.message)}
    });
  });
  document.querySelectorAll(".module-form").forEach(form=>{
    form.addEventListener("submit",async event=>{
      event.preventDefault();
      try{await api(`/api/admin/courses/${form.dataset.productId}/modules`,{method:"POST",body:new FormData(form)});location.reload()}catch(error){alert(error.message)}
    });
  });
  document.querySelectorAll(".lesson-form").forEach(form=>{
    form.addEventListener("submit",async event=>{
      event.preventDefault();
      try{await api(`/api/admin/modules/${form.dataset.moduleId}/lessons`,{method:"POST",body:new FormData(form)});location.reload()}catch(error){alert(error.message)}
    });
  });
  const contactForm=document.getElementById("contact-form");
  if(contactForm)contactForm.addEventListener("submit",async event=>{
    event.preventDefault();
    try{const result=await api("/api/contact",{method:"POST",body:new FormData(contactForm)});document.getElementById("contact-message").textContent=result.message;contactForm.reset()}catch(error){document.getElementById("contact-message").textContent=error.message}
  });
  const ordersSearch=document.getElementById("orders-search");
  const ordersPayment=document.getElementById("orders-payment-filter");
  const ordersMethod=document.getElementById("orders-method-filter");
  const ordersStatus=document.getElementById("orders-status-filter");
  async function loadOrders(){
    if(!document.getElementById("orders-table-body"))return;
    const params=new URLSearchParams({
      search:ordersSearch?ordersSearch.value:"",
      payment_filter:ordersPayment?ordersPayment.value:"",
      status_filter:ordersStatus?ordersStatus.value:"",
      method_filter:ordersMethod?ordersMethod.value:"",
    });
    try{
      const rows=await api(`/api/admin/orders?${params}`);
      document.getElementById("orders-table-body").innerHTML=rows.map(o=>`<tr><td><strong>${o.order_number}</strong></td><td>${o.customer}</td><td>${o.item_count}</td><td>Rs. ${o.total}</td><td><span class="badge">${o.payment_method==="razorpay_test"?"Razorpay Test":o.payment_method}</span></td><td><span class="badge">${o.payment_status}</span></td><td><span class="badge">${o.status}</span></td><td>${new Date(o.date).toLocaleDateString("en-IN")}</td><td><a class="button secondary small" href="/admin/orders/${o.id}">View</a></td></tr>`).join("")||'<tr><td colspan="9" class="empty-state">No orders found.</td></tr>';
    }catch(error){console.error(error)}
  }
  if(ordersSearch){ordersSearch.addEventListener("input",loadOrders)}
  if(ordersPayment){ordersPayment.addEventListener("change",loadOrders)}
  if(ordersMethod){ordersMethod.addEventListener("change",loadOrders)}
  if(ordersStatus){ordersStatus.addEventListener("change",loadOrders)}
  loadOrders();
});
async function approveOrder(orderId){const message=document.getElementById("admin-action-message");try{const result=await api(`/api/admin/orders/${orderId}/approve`,{method:"POST"});message.textContent=result.awb_number?`Approved. AWB: ${result.awb_number}`:"Order approved";setTimeout(()=>location.reload(),700)}catch(error){message.textContent=error.message}}
async function generateShipment(orderId){const message=document.getElementById("admin-action-message");try{const result=await api(`/api/admin/orders/${orderId}/shipment`,{method:"POST"});message.textContent=`Shipment created. AWB: ${result.awb_number} (${result.courier})`;setTimeout(()=>location.reload(),700)}catch(error){message.textContent=error.message}}
async function advanceShipment(shipmentId){
  const message=document.getElementById("shipment-action-message")||document.getElementById("admin-action-message");
  try{
    const result=await api(`/api/admin/shipments/${shipmentId}/advance`,{method:"POST"});
    if(message)message.textContent=`Tracking advanced to ${result.shipment_status}.`;
    setTimeout(()=>location.reload(),700);
  }catch(error){if(message)message.textContent=error.message}
}
async function rejectOrder(orderId){const reason=prompt("Rejection reason","Rejected by administrator");if(reason===null)return;const message=document.getElementById("admin-action-message");try{await api(`/api/admin/orders/${orderId}/reject?reason=${encodeURIComponent(reason)}`,{method:"POST"});message.textContent="Order rejected";setTimeout(()=>location.reload(),700)}catch(error){message.textContent=error.message}}
async function updateOrderStatus(orderId){const status=document.getElementById("status-update").value;const message=document.getElementById("admin-action-message");try{await api(`/api/admin/orders/${orderId}/status?status_value=${encodeURIComponent(status)}`,{method:"POST"});message.textContent="Status updated";setTimeout(()=>location.reload(),700)}catch(error){message.textContent=error.message}}
async function toggleCourse(productId){try{await api(`/api/admin/courses/${productId}/toggle`,{method:"POST"});location.reload()}catch(error){alert(error.message)}}
async function deleteCourse(productId){if(!confirm("Delete or safely deactivate this course?"))return;try{const result=await api(`/api/admin/courses/${productId}/delete`,{method:"POST"});alert(result.message);location.reload()}catch(error){alert(error.message)}}
async function deleteModule(moduleId){if(!confirm("Delete this module and its lessons?"))return;try{await api(`/api/admin/modules/${moduleId}/delete`,{method:"POST"});location.reload()}catch(error){alert(error.message)}}
