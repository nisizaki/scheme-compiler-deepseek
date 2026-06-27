;; list operations
(define (length lst)
  (if (null? lst)
      0
      (+ 1 (length (cdr lst)))))

(define (sum lst)
  (if (null? lst)
      0
      (+ (car lst) (sum (cdr lst)))))

(define my-list (cons 1 (cons 2 (cons 3 '()))))

(+ (length my-list) (sum my-list))
