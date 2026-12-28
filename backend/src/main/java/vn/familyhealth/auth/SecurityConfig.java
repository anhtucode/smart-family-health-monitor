package vn.familyhealth.auth;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.*;
import org.springframework.boot.web.servlet.FilterRegistrationBean;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.UsernamePasswordAuthenticationFilter;

@Configuration
public class SecurityConfig {
    @Bean PasswordEncoder passwordEncoder(@Value("${app.auth.bcrypt-strength:12}") int strength) { return new BCryptPasswordEncoder(strength); }
    @Bean FilterRegistrationBean<BearerFilter> bearerRegistration(BearerFilter bearer) {
        var registration=new FilterRegistrationBean<>(bearer);registration.setEnabled(false);return registration;
    }
    @Bean SecurityFilterChain security(HttpSecurity http,BearerFilter bearer) throws Exception {
        return http.csrf(c->c.disable())
            .sessionManagement(s->s.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
            .authorizeHttpRequests(a->a.requestMatchers("/api/auth/register","/api/auth/login","/actuator/health","/error").permitAll().anyRequest().authenticated())
            .exceptionHandling(e->e.authenticationEntryPoint((req,res,ex)-> {
                res.setStatus(401);res.setContentType("application/json;charset=UTF-8");
                res.getWriter().write("{\"error\":{\"code\":\"UNAUTHORIZED\",\"message\":\"Authentication required\"}}");
            }))
            .addFilterBefore(bearer,UsernamePasswordAuthenticationFilter.class).build();
    }
}
