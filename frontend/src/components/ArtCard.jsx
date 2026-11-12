import { Link } from "../router.jsx";
import { useCart, useSession, useToast } from "../state.jsx";
import { Cart, Check } from "./icons.jsx";
import { Coin, Price, fmt } from "./ui.jsx";

/** Cart snapshot of a marketplace listing (see CartProvider). */
export function cartItem(listing) {
  return {
    listing_id: listing.id,
    asset_id: listing.asset.id,
    title: listing.asset.title,
    image_url: listing.asset.image_url,
    price: listing.price,
    seller: listing.seller.nickname,
  };
}

function CartButton({ listing }) {
  const { user } = useSession();
  const cart = useCart();
  const toast = useToast();
  if (listing.seller.id === user.id) return <span className="tag">Yours</span>;
  const inCart = cart.has(listing.id);
  return (
    <button
      type="button"
      className={`icon-btn icon-btn-sm cart-btn${inCart ? " on" : ""}`}
      aria-label={inCart ? `Remove ${listing.asset.title} from cart` : `Add ${listing.asset.title} to cart`}
      aria-pressed={inCart}
      onClick={(e) => {
        e.preventDefault();
        if (inCart) cart.remove(listing.id);
        else {
          cart.add(cartItem(listing));
          toast(`“${listing.asset.title}” added to cart. Bold move.`);
        }
      }}
    >
      {inCart ? <Check size={18} /> : <Cart size={18} />}
    </button>
  );
}

const TILTS = [-1.2, 0.8, -0.5, 1.1, -0.9, 0.6];

/**
 * A framed print with its caption written on the polaroid's wide bottom
 * border. Frames tilt a little, alternating, like a wall of polaroids.
 */
function Polaroid({ to, image, title, index, action, children }) {
  return (
    <article className="polaroid" style={{ "--tilt": `${TILTS[index % TILTS.length]}deg` }}>
      <Link to={to} className="polaroid-img" tabIndex={-1} aria-hidden="true">
        <img src={image} alt="" loading="lazy" draggable="false" />
      </Link>
      {action && <div className="polaroid-action">{action}</div>}
      <div className="polaroid-caption">
        <Link to={to} className="polaroid-title">{title}</Link>
        <p className="polaroid-sub">{children}</p>
      </div>
    </article>
  );
}

function Amount({ value }) {
  return (
    <span className="polaroid-price">
      <Coin size={18} />
      <b>{fmt(value)} nrt</b>
    </span>
  );
}

const Dot = () => <span className="polaroid-dot" aria-hidden="true">·</span>;

export function ListingCard({ listing, index = 0 }) {
  const { user } = useSession();
  const mine = listing.seller.id === user.id;
  const resale = listing.seller.id !== listing.asset.creator.id;
  return (
    <Polaroid
      to={`/asset/${listing.asset.id}`}
      image={listing.asset.image_url}
      title={listing.asset.title}
      index={index}
      action={!mine && <CartButton listing={listing} />}
    >
      <Amount value={listing.price} />
      <Dot />
      <span>{mine ? "yours" : resale ? `resale · @${listing.seller.nickname}` : `@${listing.asset.creator.nickname}`}</span>
    </Polaroid>
  );
}

export function ListingRow({ listing }) {
  const sellerIsCreator = listing.seller.id === listing.asset.creator.id;
  return (
    <article className="art-row">
      <Link to={`/asset/${listing.asset.id}`} className="art-row-thumb" tabIndex={-1} aria-hidden="true">
        <img src={listing.asset.image_url} alt="" loading="lazy" />
      </Link>
      <div className="art-row-text">
        <Link to={`/asset/${listing.asset.id}`} className="art-title">{listing.asset.title}</Link>
        <span className="art-by">
          by @{listing.asset.creator.nickname}
          {!sellerIsCreator && <> · sold by @{listing.seller.nickname}</>}
        </span>
        <code className="art-row-hash">{listing.asset.sha256.slice(0, 16)}…</code>
      </div>
      <div className="art-buy">
        <Price value={listing.price} />
        <CartButton listing={listing} />
      </div>
    </article>
  );
}

/** An owned asset (collection / profile pages). */
export function AssetCard({ asset, index = 0, showStatus = false }) {
  const firstOwner = asset.owner.id === asset.creator.id;
  return (
    <Polaroid to={`/asset/${asset.id}`} image={asset.image_url} title={asset.title} index={index}>
      {asset.listing ? (
        <>
          <Amount value={asset.listing.price} />
          <Dot />
        </>
      ) : (
        showStatus && (
          <>
            <span>not listed</span>
            <Dot />
          </>
        )
      )}
      <span>{firstOwner ? "first owner" : `by @${asset.creator.nickname}`}</span>
    </Polaroid>
  );
}
